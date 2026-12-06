"""Publish decisions with source versions and serialize corrections with policy changes."""
from datetime import datetime
from uuid import uuid4

from sqlalchemy import and_, select

from campus_backend.core.errors import AppError
from campus_backend.core.persistence import storage_errors, write_transaction
from campus_backend.notices.persistence.models import Notice, NoticeVersion
from campus_backend.notices.persistence.source_context import source_ids_for, with_source_ids

from .. import _readable_payload, assemble_decision, infer_topics
from ..categories import current_category
from ..contests import edition_key, match_contest, validate_policy
from ..validation import Replacement
from .models import ChangeRow, DecisionRow, PolicyRow


def _require_version(expected, actual):
    if type(expected) is not int or expected < 0:
        raise ValueError('expected_version 必须为非负整数')
    if expected != actual:
        raise AppError(409, 'version_conflict', '记录已变更，请重新读取后再提交')


def _policies(db, contest_id=None):
    query = select(PolicyRow.record).order_by(PolicyRow.contest_id, PolicyRow.edition, PolicyRow.basis_key)
    if contest_id:
        query = query.where(PolicyRow.contest_id == contest_id)
    return list(db.scalars(query))


def _legacy_topic(document):
    # An existing pre-0009 publication keeps its product rules until republished.
    return infer_topics([document], backend='rules')[0]


def _automatic(db, document, topic, *, now=None, method=None):
    return assemble_decision(document, topic, now=now or datetime.fromisoformat(document['created_at']),
                             policy=_policies(db), backend=method)


def publish_decision(db, document, *, topic=None, method=None):
    """Save the topic inferred before the transaction; policy replay reuses that topic."""
    key = document['notice_id'], document['content_version']
    row = db.get(DecisionRow, key)
    if row is not None and row.corrected:
        return row
    if topic is None:
        topic = row.topic if row else _legacy_topic(document)
    effective_method = method or (row.method if row is not None else 'rules')
    value = _automatic(db, document, topic, method=effective_method)
    if row is None:
        row = DecisionRow(notice_id=key[0], content_version=key[1], decision=value,
                          corrected=False, topic=list(topic), method=effective_method)
        db.add(row)
    else:
        if row.decision != value | {'version': row.decision['version']}:
            row.decision = value | {'version': row.decision['version'] + 1}
        row.topic = list(topic)
        if method:
            row.method = method
    return row


def _present(row, document, now):
    value = row.decision | {'category': current_category(row.decision['category'])}
    if not row.corrected and value['admission'] == 'eligible':
        from .. import participation_window
        value['open_state'], value['closes_at'], _ = participation_window(_readable_payload(document, row.method), now)
    elif value['closes_at'] and now >= datetime.fromisoformat(value['closes_at']):
        value['open_state'] = 'closed'
    return value


def _audit(db, *, kind, key, before, after, version, actor, reason, now, **details):
    if not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not reason.strip():
        raise ValueError('修订须提供操作者和理由')
    receipt = dict(change_id=uuid4().hex, version=version, applied_at=now.isoformat())
    db.add(ChangeRow(id=receipt['change_id'], entry=receipt | dict(
        kind=kind, key=key, before=before, after=after, actor=actor, reason=reason, **details)))
    return receipt


class DecisionStore:
    """Internal handoff for modules 4, 5 and trusted module 7 maintenance callers."""
    def __init__(self, session_factory):
        self.factory = session_factory

    def current(self, notice_id, *, now):
        with self.factory() as db, storage_errors():
            notice = db.get(Notice, notice_id)
            if not notice or not notice.current_version:
                return None
            key = (notice_id, notice.current_version)
            source = db.get(NoticeVersion, key)
            row = db.get(DecisionRow, key)
            if row is None:  # Versions collected before migration 0009.
                return _automatic(db, source.document, _legacy_topic(source.document), now=now)
            return _present(row, source.document, now)

    def subscription_context(self, notice_id, *, now):
        """Read one coherent available version plus live policy and edition binding."""
        with self.factory() as db, storage_errors():
            notice = db.get(Notice, notice_id)
            if not notice or not notice.current_version:
                return None
            key = (notice_id, notice.current_version)
            source = db.get(NoticeVersion, key)
            if source is None or not source.document:
                return None
            row = db.get(DecisionRow, key)
            decision = (_present(row, source.document, now) if row else
                        _automatic(db, source.document, _legacy_topic(source.document), now=now))
            document = with_source_ids(source.document, source_ids_for(db, notice))
            return dict(decision=decision, document=document, corrected=bool(row and row.corrected),
                        latest_version=notice.latest_version, edition=row.edition if row else None,
                        policies=_policies(db, decision['contest_id']) if decision['contest_id'] else [])

    def correct(self, request, *, actor, now, edition=None):
        value = Replacement.model_validate(request['replacement']).model_dump()
        key = request['notice_id'], request['content_version']
        if key != (value['notice_id'], value['content_version']):
            raise ValueError('判定与修正单的原文编号或版本不符')
        with self.factory() as db, write_transaction(db):
            notice = db.get(Notice, key[0])
            if notice is None:
                raise AppError(404, 'notice_not_found', '未找到该通知')
            if notice.latest_version != key[1] or notice.current_version != key[1]:
                raise AppError(409, 'version_conflict', '官网原文已换版或仍在处理')
            document = db.get(NoticeVersion, key).document
            row = db.get(DecisionRow, key) or publish_decision(db, document)
            _require_version(request['expected_version'], row.decision['version'])
            binding = edition_key(edition) if edition else row.edition
            if value['contest_id'] != row.decision['contest_id'] and not edition:
                binding = None
            contest = (match_contest(document['payload'], _policies(db), edition=binding,
                                     reviewed_id=value['contest_id']) if value['category'] == 'competition' else None)
            if value['contest_policy'] == 'confirmed' and any(
                value[k] != contest[k] for k in ('contest_id', 'contest_policy', 'competition_matches')
            ):
                raise ValueError('竞赛匹配须有本届、该赛道的有效认定')
            allowed = {'title'} | {s['location'] for s in document['payload'].get('segments', [])}
            if contest:
                allowed.update(contest['evidence'])
            if not set(value['evidence']) <= allowed:
                raise ValueError('证据位置不属于当前原文或现届政策')
            if value['contest_policy'] == 'confirmed':
                value['evidence'] = list(dict.fromkeys(value['evidence'] + contest['evidence']))
            before = row.decision
            changed = value != {k:v for k,v in before.items() if k != 'version'}
            changed = changed or binding != row.edition
            old_binding, row.edition = row.edition, binding
            row.decision = value | {'version': before['version'] + int(changed)}
            row.corrected = True
            return _audit(db, kind='correction', key=list(key), before=before, after=row.decision,
                          version=row.decision['version'], actor=actor, reason=request['reason'], now=now,
                          edition_before=old_binding, edition_after=binding)

    def policy(self, contest_id, edition, basis):
        with self.factory() as db, storage_errors():
            row = db.get(PolicyRow, (contest_id, edition_key(edition), basis or ''))
            return dict(record=row.record, version=row.version) if row else dict(record=None, version=0)

    def set_policy(self, request, *, actor, now):
        record = {k:request[k] for k in ('contest_id', 'edition', 'basis', 'policy_status', 'source_url', 'reason')}
        validate_policy(record)
        record['edition'] = edition_key(record['edition'])
        key = (record['contest_id'], record['edition'], record['basis'] or '')
        with self.factory() as db, write_transaction(db):
            row = db.get(PolicyRow, key)
            version = row.version if row else 0
            _require_version(request['expected_version'], version)
            before = row.record if row else None
            if before != record:
                previous_policies = _policies(db, key[0])
                # A policy revision only refreshes snapshots already linked to
                # this contest. Historical documents remain untouched until publication.
                sources = list(db.scalars(select(NoticeVersion).join(Notice, and_(
                    Notice.id == NoticeVersion.notice_id, Notice.current_version == NoticeVersion.content_version
                )).join(DecisionRow, and_(
                    DecisionRow.notice_id == NoticeVersion.notice_id,
                    DecisionRow.content_version == NoticeVersion.content_version
                )).where(DecisionRow.decision['contest_id'].as_string() == key[0])))
                version += 1
                if row is None:
                    row = PolicyRow(contest_id=key[0], edition=key[1], basis_key=key[2])
                    db.add(row)
                row.record, row.version = record, version
                db.flush()
                for source in sources:
                    decision = db.get(DecisionRow, (source.notice_id, source.content_version))
                    if not decision.corrected:
                        publish_decision(db, source.document)
                    elif decision.decision['contest_id'] == key[0]:
                        self._refresh_corrected_contest(db, decision, source.document, previous_policies)
            return _audit(db, kind='policy', key=list(key), before=before, after=record,
                          version=version, actor=actor, reason=record['reason'], now=now)

    @staticmethod
    def _refresh_corrected_contest(db, row, document, previous_policies):
        old = row.decision
        binding = dict(edition=row.edition, reviewed_id=old['contest_id'])
        match = match_contest(document['payload'], _policies(db, old['contest_id']), **binding)
        previous_match = match_contest(document['payload'], previous_policies, **binding)
        if match['contest_id'] != old['contest_id'] or match == previous_match:
            return
        old_sources = {p['source_url'] for p in previous_policies}
        refs = [loc for loc in old['evidence'] if loc not in old_sources]
        new = old | {k:match[k] for k in ('contest_policy', 'competition_matches')}
        new['evidence'] = list(dict.fromkeys(refs + match['evidence']))
        new['reason'] = '准入、分类和适用对象经人工复核。' + match['reason']
        row.decision = new | {'version': old['version'] + 1}

    def change(self, change_id):
        with self.factory() as db, storage_errors():
            row = db.get(ChangeRow, change_id)
            return row.entry if row else None
