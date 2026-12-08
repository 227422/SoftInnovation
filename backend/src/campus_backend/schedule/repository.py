"""SQL boundary for schedule reads, priority merges and existing durable job leases."""
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, tuple_

from campus_backend.collection.persistence.models import Job
from campus_backend.community.persistence.models import CommunityPost
from campus_backend.core.persistence import storage_errors, write_transaction
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notices.persistence.models import Notice, NoticeSource, NoticeVersion
from .flame import as_datetime
from .models import LiveEdition, LiveNode


def node_signature(node):
    return [node.get(key) for key in ('contest_id', 'edition_key', 'track_key', 'stage_type',
        'source_notice_id', 'evidence_quote', 'start_at', 'end_at')]


def _record(row):
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


def _job_id(notice_id, version):
    return f'schedule:{notice_id}:{version}'


class ScheduleRepository:
    def __init__(self, factory):
        self.factory = factory

    def _contexts(self, db, rows):
        ids = [notice.id for notice, version, decision in rows]
        publications = {}
        if ids:
            for notice_id, source_id in db.execute(select(NoticeSource.notice_id, NoticeSource.source_id)
                                                   .where(NoticeSource.notice_id.in_(ids))):
                publications.setdefault(notice_id, []).append(source_id)
        result = []
        for notice, version, decision in rows:
            if not version.document or not isinstance(version.document.get('payload'), dict):
                continue
            payload = version.document['payload']
            payload = payload | {'notice_id': notice.id, 'content_version': version.content_version,
                'source_url': payload.get('source_url') or notice.source_url,
                'source_id': payload.get('source_id') or notice.source_id,
                'source_ids': sorted(set(publications.get(notice.id, []) + [notice.source_id]))}
            result.append(dict(notice_id=notice.id, content_version=version.content_version,
                payload=payload, decision=dict(decision.decision), corrected=decision.corrected))
        return result

    @staticmethod
    def _context_query():
        return select(Notice, NoticeVersion, DecisionRow).join(NoticeVersion, and_(
            Notice.id == NoticeVersion.notice_id, Notice.current_version == NoticeVersion.content_version
        )).join(DecisionRow, and_(DecisionRow.notice_id == Notice.id,
                                 DecisionRow.content_version == Notice.current_version))

    def snapshot(self):
        """Bounded query count; GET never infers/rejudges a notice or calls a model."""
        with self.factory() as db, storage_errors():
            nodes = [_record(row) for row in db.scalars(select(LiveNode))]
            editions = {_key(row): _record(row) for row in db.scalars(select(LiveEdition))}
            rows = db.execute(self._context_query().where(
                DecisionRow.decision['category'].as_string() == 'competition',
                DecisionRow.decision['admission'].as_string() == 'eligible')).all()
            contexts = self._contexts(db, rows)
            # A single grouped query, independent of the number of competitions.
            counts = dict(db.execute(select(CommunityPost.contest_id, func.count()).where(
                CommunityPost.status == 'visible', CommunityPost.contest_id.is_not(None)
            ).group_by(CommunityPost.contest_id)).all())
            jobs = db.execute(select(Job.id, Job.state, Job.payload['notice_id'].as_string().label('notice_id'),
                Job.payload['decision_version'].as_integer().label('decision_version'),
                Job.payload['node_keys'].label('node_keys'), Job.payload['contest_ids'].label('contest_ids')
            ).where(Job.kind == 'schedule')).all()
            jobs_by_id = {row.id: row for row in jobs}
            synced_notices = {row.notice_id for row in jobs}
            for context in contexts:
                row = jobs_by_id.get(_job_id(context['notice_id'], context['content_version']))
                verified = row and row.state == 'done' and row.decision_version == context['decision']['version']
                context['synced_before'] = context['notice_id'] in synced_notices
                context['synced_keys'] = (row.node_keys or []) if verified else []
                context['contest_ids'] = set(row.contest_ids or []) if verified else set()
                if context['decision'].get('contest_id'):
                    context['contest_ids'].add(context['decision']['contest_id'])
            return dict(nodes=nodes, editions=editions, contexts=contexts, post_counts=counts)

    def visible_alternatives(self, contexts, winners):
        """Read only current saved groups that could fill an uncovered user-visible slot."""
        occupied = {tuple(node_signature(n)[:4]) for n in winners}
        wanted = {}
        for ctx in contexts:
            signatures = {tuple(s) for s in ctx['synced_keys'] if tuple(s[:4]) not in occupied}
            if signatures:
                key = (_job_id(ctx['notice_id'], ctx['content_version']), ctx['decision']['version'])
                wanted[key] = signatures
        if not wanted:
            return []
        by_slot = {}
        version = Job.payload['decision_version'].as_integer()
        groups = Job.payload['verified_groups']
        query = self._current_jobs().with_only_columns(Job.id, version, groups).where(
            tuple_(Job.id, version).in_(wanted)).order_by(Job.updated_at, Job.id)
        with self.factory() as db, storage_errors():
            for job_id, decision_version, stored in db.execute(query):
                for group in stored or ():
                    for node in group['nodes']:
                        candidate = node | {k: group[k] for k in ('contest_id','edition_key','track_key','edition_label')}
                        signature = tuple(node_signature(candidate))
                        if signature not in wanted[(job_id, decision_version)]:
                            continue
                        key = signature[:4]
                        priority = (candidate['priority_rank'], as_datetime(candidate['published_at']))
                        if key not in by_slot or priority >= by_slot[key][0]:
                            by_slot[key] = (priority, candidate)
        return [node for _, node in by_slot.values()]

    def reconcile_withdrawals(self, *, now):
        """Retire withdrawn winners even if there are no documents to extract."""
        eligible = self._context_query().with_only_columns(Notice.id).where(
            DecisionRow.decision['admission'].as_string() == 'eligible',
            DecisionRow.decision['category'].as_string() == 'competition')
        managed = select(Job.payload['notice_id'].as_string()).where(Job.kind == 'schedule')
        stale = select(LiveNode).where(LiveNode.priority_rank < 40, LiveNode.source_notice_id.in_(managed),
                                       LiveNode.source_notice_id.not_in(eligible))
        with self.factory() as db, storage_errors():
            if db.scalar(stale.limit(1)) is not None:
                with write_transaction(db):
                    self._restore_alternatives(db, db.scalars(stale).all(), now)

    def candidates(self, *, now, limit=100):
        with self.factory() as db, storage_errors():
            decision_changed = Job.payload['decision_version'].as_integer().is_distinct_from(
                DecisionRow.decision['version'].as_integer())
            unattempted = or_(Job.id.is_(None), decision_changed)
            query = self._context_query().outerjoin(Job, Job.id == (
                'schedule:' + Notice.id + ':' + Notice.current_version)).where(
                    DecisionRow.decision['category'].as_string() == 'competition',
                    DecisionRow.decision['admission'].as_string() == 'eligible',
                    or_(unattempted, and_(Job.state != 'done', Job.due_at <= now.timestamp(),
                        or_(Job.lease_until.is_(None), Job.lease_until <= now.timestamp()))))
            rows = db.execute(query.order_by(unattempted.desc(), Job.due_at,
                NoticeVersion.processed_at.desc(), Notice.id).limit(limit)).all()
            return self._contexts(db, rows)

    def claim(self, context, *, now):
        key = _job_id(context['notice_id'], context['content_version'])
        with self.factory() as db, write_transaction(db):
            version = context['decision']['version']
            notice_id, content_version = context['notice_id'], context['content_version']
            notice = db.get(Notice, notice_id)
            decision = db.get(DecisionRow, (notice_id, content_version))
            if (not notice or notice.current_version != content_version or not decision
                    or decision.decision['version'] != version or decision.decision['admission'] != 'eligible'
                    or decision.decision['category'] != 'competition'):
                return None
            row = db.get(Job, key)
            if row and row.payload.get('decision_version') == version and (
                    row.state == 'done' or row.due_at > now.timestamp()
                    or (row.lease_until is not None and row.lease_until > now.timestamp())):
                return None
            token = uuid4().hex
            if row is None:
                row = Job(id=key, kind='schedule', source_id=context['payload']['source_id'],
                    payload={}, attempts=0, due_at=now.timestamp(), updated_at=now.timestamp())
                db.add(row)
            row.state, row.lease_token, row.lease_until = 'running', token, now.timestamp()+900
            row.due_at = now.timestamp()
            row.attempts += 1
            row.payload = dict(notice_id=context['notice_id'], content_version=context['content_version'],
                               decision_version=version)
            row.updated_at = now.timestamp()
            return dict(id=key, token=token)

    def finish(self, claim, groups, *, now):
        with self.factory() as db, write_transaction(db):
            job = db.get(Job, claim['id'])
            if (not job or job.lease_token != claim['token'] or job.state != 'running'
                    or job.lease_until is None or job.lease_until <= now.timestamp()):
                return False
            notice_id, version = job.payload['notice_id'], job.payload['content_version']
            notice, decision = db.get(Notice, notice_id), db.get(DecisionRow, (notice_id, version))
            valid = (notice and notice.current_version == version and decision
                and decision.decision.get('admission') == 'eligible'
                and decision.decision.get('category') == 'competition'
                and decision.decision.get('version') == job.payload['decision_version'])
            if valid:
                fixed_id = decision.decision.get('contest_id') if decision.corrected else None
                if fixed_id:
                    groups = [g for g in groups if g['contest_id'] == fixed_id]
                self._retire_prior_nodes(db, notice_id, groups, now)
            if groups and valid:
                self._merge(db, groups, now)
                job.state = 'done'
                signatures = []
                for group in groups:
                    for node in group['nodes']:
                        signatures.append(node_signature(node | {k: group[k] for k in
                            ('contest_id','edition_key','track_key')}))
                job.payload = job.payload | {'contest_ids': sorted({g['contest_id'] for g in groups}),
                                               'node_keys': signatures, 'verified_groups': groups}
                job.last_error = None
            else:
                # The ordinary collector never claims schedule jobs. Retry bounded
                # failures only on a later sync, allowing other notices to proceed.
                job.state, job.due_at = 'pending', now.timestamp()+6*3600
                job.last_error = 'schedule_no_verified_nodes' if valid else 'schedule_version_changed'
            job.lease_token, job.lease_until, job.updated_at = None, None, now.timestamp()
            return bool(groups and valid)

    @staticmethod
    def _current_jobs():
        return select(Job).join(Notice, Job.id == 'schedule:' + Notice.id + ':' + Notice.current_version
            ).join(DecisionRow, and_(DecisionRow.notice_id == Notice.id,
                                   DecisionRow.content_version == Notice.current_version)).where(
                Job.kind == 'schedule', Job.state == 'done',
                Job.payload['decision_version'].as_integer() == DecisionRow.decision['version'].as_integer(),
                DecisionRow.decision['category'].as_string() == 'competition',
                DecisionRow.decision['admission'].as_string() == 'eligible')

    def _retire_prior_nodes(self, db, notice_id, groups, now):
        # Recalculate this notice's outdated automatic winners. Also check any
        # incoming slot held by a *different* superseded or withdrawn source.
        touched = {(g['contest_id'], g['edition_key'], g['track_key'], n['stage_type'])
                   for g in groups for n in g['nodes']}
        retired = LiveNode.source_notice_id == notice_id
        current_jobs = self._current_jobs()
        if touched:
            slot = tuple_(LiveNode.contest_id, LiveNode.edition_key, LiveNode.track_key, LiveNode.stage_type)
            managed_sources = select(Job.payload['notice_id'].as_string()).where(Job.kind == 'schedule')
            retired = or_(retired, and_(slot.in_(touched), LiveNode.source_notice_id.in_(managed_sources),
                LiveNode.source_notice_id.not_in(current_jobs.with_only_columns(Notice.id))))
        stale = db.scalars(select(LiveNode).where(LiveNode.priority_rank < 40, retired)).all()
        self._restore_alternatives(db, stale, now)

    def _restore_alternatives(self, db, stale, now):
        if not stale:
            return
        slots = {(*_key(row), row.stage_type) for row in stale}
        for row in stale:
            db.delete(row)
        db.flush()
        # A previous runner-up from a current job still owns its full evidence.
        query = self._current_jobs().order_by(Job.updated_at, Job.id)
        for other in db.scalars(query).all():
            if 'verified_groups' not in other.payload:
                # Early schedule jobs retained signatures only. Reverify a
                # displaced runner-up against its source instead of inferring a rank.
                if any(tuple(key[:4]) in slots for key in other.payload.get('node_keys', [])):
                    other.state, other.due_at = 'pending', now.timestamp()
                    other.updated_at, other.last_error = now.timestamp(), 'schedule_reverify_prior_evidence'
                continue
            for group in other.payload['verified_groups']:
                key = (group['contest_id'], group['edition_key'], group['track_key'])
                nodes = [node for node in group['nodes'] if (*key, node['stage_type']) in slots]
                if nodes:
                    self._merge(db, [group | {'nodes': nodes}], now)

    def merge(self, groups, *, now):
        """Trusted internal merge also supports future manual_override producers."""
        with self.factory() as db, write_transaction(db):
            return self._merge(db, groups, now)

    def _merge(self, db, groups, now):
        changed = 0
        for group in groups:
            key = tuple(group[field] for field in ('contest_id','edition_key','track_key'))
            edition = db.get(LiveEdition, key)
            if edition is None:
                edition = LiveEdition(**dict(zip(('contest_id','edition_key','track_key'), key)),
                    edition_label=group['edition_label'], data_source=group['data_source'],
                    updated_at=now.timestamp(), last_notice_id=None)
                db.add(edition)
                db.flush()
            for node in group['nodes']:
                old = db.get(LiveNode, (*key, node['stage_type']))
                if old is not None and (old.priority_rank > node['priority_rank'] or
                    (old.priority_rank == node['priority_rank'] and
                     as_datetime(old.published_at) > as_datetime(node['published_at']))):
                    continue
                fields = {column.name: node.get(column.name) for column in LiveNode.__table__.columns
                          if column.name not in ('contest_id','edition_key','track_key')}
                if old is None:
                    db.add(LiveNode(**dict(zip(('contest_id','edition_key','track_key'), key)), **fields))
                else:
                    for name, value in fields.items():
                        setattr(old, name, value)
                edition.edition_label, edition.data_source = group['edition_label'], group['data_source']
                edition.updated_at, edition.last_notice_id = now.timestamp(), node.get('source_notice_id')
                changed += 1
                db.flush()
        return changed


def _key(row):
    return row.contest_id, row.edition_key, row.track_key
