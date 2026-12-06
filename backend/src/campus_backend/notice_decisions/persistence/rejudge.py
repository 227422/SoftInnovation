"""Local, repeatable rule replay of current versions; never recollect source data."""
from copy import deepcopy
from datetime import datetime, timezone

from sqlalchemy import select

from campus_backend.classification.service import analyze_document
from campus_backend.classification.verdict import build_verdict
from campus_backend.core.persistence import storage_errors, write_transaction
from campus_backend.notices.persistence.models import Notice, NoticeVersion

from .. import assemble_decision, infer_topics
from .models import DecisionRow
from .repository import _policies


def _analysis(document, previous, *, now, admitted_at):
    # Match the reading path's lifecycle input without changing stored originals.
    calculation = document
    if admitted_at is not None:
        calculation = document | {'payload': document['payload'] | {
            'first_seen_at': datetime.fromtimestamp(admitted_at, timezone.utc).isoformat()}}
    fresh = analyze_document(calculation, now=now)
    payload = deepcopy(previous['payload']) if previous else deepcopy(fresh['payload'])
    for key in ('student_scope', 'evidence_check', 'admission', 'lifecycle', 'visibility'):
        payload[key] = fresh['payload'][key]
    if payload['admission']['status'] != 'eligible':
        payload['lifecycle'].update(admitted=False, admission_status=payload['admission']['status'])
        payload['visibility'].update(visible=False, status='hidden', reason=payload['admission']['reason'])
    payload['verdict'] = build_verdict(document, payload, previous=payload.get('verdict'))
    return fresh | {'payload': payload, 'producer': previous['producer'] if previous else fresh['producer']}


def _same_analysis(left, right):
    if left is None:
        return False
    def stable(value):
        payload = deepcopy(value['payload'])
        payload.get('lifecycle', {}).pop('evaluated_at', None)
        return payload
    return stable(left) == stable(right)


def rejudge_current(factory, *, now, dry_run=False, notice_ids=None):
    """Refresh current rule decisions, preserving corrections and immutable inputs.

    Inference runs outside the write lock. Each commit rechecks the current
    document and manual-correction flag, and reads current competition policy.
    ``dry_run`` computes the same candidates without reserving/writing the DB.
    """
    if now.utcoffset() is None:
        raise ValueError('判定时间必须带时区')
    summary = dict(backend='rules', dry_run=dry_run, scanned=0, changed=0,
                   unchanged=0, skipped_corrected=0, skipped_stale=0,
                   admissions={'eligible': 0, 'excluded': 0, 'review': 0})
    with factory() as db, storage_errors():
        query = select(NoticeVersion).join(Notice, (Notice.id == NoticeVersion.notice_id) &
                                          (Notice.current_version == NoticeVersion.content_version))
        if notice_ids is not None:
            query = query.where(Notice.id.in_(notice_ids))
        documents = [deepcopy(version.document) for version in db.scalars(query.order_by(Notice.id))
                     if version.document]
    for document in documents:
        summary['scanned'] += 1
        key = document['notice_id'], document['content_version']
        with factory() as db, storage_errors():
            row = db.get(DecisionRow, key)
            if row and row.corrected:
                summary['skipped_corrected'] += 1
                continue
            source = db.get(NoticeVersion, key)
            previous_analysis = deepcopy(source.analysis) if source else None
            notice = db.get(Notice, key[0])
            admitted_at = notice.admitted_at if notice else None
        topic = infer_topics([document], backend='rules')[0]
        analysis = _analysis(document, previous_analysis, now=now, admitted_at=admitted_at)
        with factory() as db:
            # A dry run needs the same coherent read, without entering a write transaction.
            with storage_errors() if dry_run else write_transaction(db):
                notice = db.get(Notice, key[0])
                source = db.get(NoticeVersion, key)
                row = db.get(DecisionRow, key)
                if row and row.corrected:
                    summary['skipped_corrected'] += 1
                    continue
                if (not notice or notice.current_version != key[1] or source is None
                        or source.document != document or source.analysis != previous_analysis
                        or notice.admitted_at != admitted_at):
                    summary['skipped_stale'] += 1
                    continue
                value = assemble_decision(document, topic, now=now, policy=_policies(db),
                                          edition=row.edition if row else None, backend='rules')
                old = row.decision if row else None
                different = old is None or value != old | {'version': 1}
                value['version'] = (old['version'] + int(different)) if old else 1
                analysis_changed = not _same_analysis(source.analysis, analysis)
                changed = different or analysis_changed or row.topic != list(topic) or row.method != 'rules'
                summary['admissions'][value['admission']] += 1
                summary['changed' if changed else 'unchanged'] += 1
                if dry_run or not changed:
                    continue
                if row is None:
                    db.add(DecisionRow(notice_id=key[0], content_version=key[1], decision=value,
                                       topic=list(topic), method='rules', corrected=False))
                else:
                    row.decision, row.topic, row.method = value, list(topic), 'rules'
                if analysis_changed:
                    source.analysis = analysis
    return summary
