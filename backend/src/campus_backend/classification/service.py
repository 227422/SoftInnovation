"""Adapt the unchanged campus_notice 1.0 rules to versioned collector stages."""
from copy import deepcopy
from datetime import datetime

from campus_notice.engine import analyze_batch
from campus_backend.core.artifacts import make_artifact, validate_artifact
from .admission import assess_admission, assess_evidence
from .audience_scope import evaluate_audience
from .competitions import recognize
from .lifecycle import BEIJING, as_moment, evaluate_visibility, extract_temporal_facts
from .opening import evaluate_opening
from .student_categories import CATEGORIES, CATEGORY_VERSION, student_category
from .student_scope import apply_student_scope
from .verdict import build_verdict

PRODUCER = {'name': 'campus-classification', 'version': '1.0'}


def _notice(document):
    document = validate_artifact(document, expected_stage='document')
    payload = deepcopy(document['payload'])
    if not isinstance(payload.get('title'), str) or not payload['title'].strip():
        raise ValueError('document title必须为非空字符串')
    payload['id'] = document['notice_id']
    payload['source'] = payload.get('source_name') or ''
    payload['content'] = payload.get('content') or ''
    payload['body_status'] = {'complete': 'full', 'full': 'full', 'partial': 'partial', 'title_only': 'title_only'}.get(payload.get('body_status'), 'title_only')
    if not payload['content'].strip():
        payload['body_status'] = 'title_only'
    for key in ('source_url', 'school'):
        if payload.get(key) is None:
            payload.pop(key, None)
    # Collector document metadata is not a source of official semantic facts.
    # The legacy standalone API still supports its original structured inputs;
    # this adapter derives dates and audience only from actual public text.
    payload.pop('deadline', None)
    payload.pop('audience', None)
    # title_only is an authority boundary even if an upstream failed parser left
    # text or unverified structured metadata in the payload.
    if payload['body_status'] == 'title_only':
        payload['content'] = ''
        payload.pop('deadline', None)
        payload.pop('audience', None)
    return payload


def _run(notice, profile, now):
    batch = analyze_batch([notice], profile, now=now)
    if batch['errors']:
        raise ValueError(batch['errors'][0]['message'])
    return batch['results'][0], batch['rules_version']


def _reference(document):
    return {'stage': document['stage'], 'notice_id': document['notice_id'],
            'content_version': document['content_version'], 'run_id': document['run_id']}


def analyze_document(document: dict, *, now=None, enhancer=None) -> dict:
    """Public rule analysis; no profile, account or personal routing included."""
    notice = _notice(document)
    moment = as_moment(now) if now is not None else datetime.now(BEIJING)
    result, rules_version = _run(notice, None, moment)
    student_scope = apply_student_scope(notice, result)
    facts = extract_temporal_facts(notice, now=moment)
    common = evaluate_visibility(notice, dict(result, _temporal_facts=facts), now=moment)
    evidence_check = assess_evidence(document['payload'])
    admission = assess_admission(notice, evidence=evidence_check, scope=student_scope)
    opening = evaluate_opening(notice, facts=facts, action_deadline=result['deadline'], now=moment)
    audience_scope = evaluate_audience(notice)
    contest_hint = recognize(notice.get('title', ''), notice.get('content', ''))
    payload = {'classification': deepcopy(result['classification']),
               'student_scope': deepcopy(student_scope),
               'evidence_check': deepcopy(evidence_check),
               'admission': deepcopy(admission),
               'opening': opening, 'audience_scope': audience_scope, 'contest_hint': contest_hint,
               'audience': {key: deepcopy(result['relevance'][key]) for key in ('constraints', 'evidence', 'warnings')},
               'deadline': deepcopy(result['deadline']),
               'registration_deadline': facts['registration_deadline'], 'event_end': facts['event_end'],
               'temporal_facts': facts, 'validity': common['lifecycle']['validity'],
               'lifecycle': deepcopy(common['lifecycle']), 'visibility': deepcopy(common['visibility']),
               'body_status': {'full': 'complete'}.get(notice['body_status'], notice['body_status']),
               'rules_version': rules_version,
               'evidence': {'classification': deepcopy(result['classification']['evidence']),
                            'segments': deepcopy(document['payload'].get('segments', [])),
                            'document_ref': _reference(document),
                            'source_url': notice.get('source_url', '')},
               'uncertainties': list(dict.fromkeys(result['deadline'].get('warnings', []) +
                         facts['registration_deadline'].get('warnings', []) +
                         (['正文未完整取得，结论待确认'] if notice['body_status'] != 'full' else [])))}
    if any(key in document['payload'] for key in ('deadline', 'audience')):
        payload['uncertainties'].append('文档中的附加结构化截止或受众字段未作为官方事实，已按原文重新识别')
    payload['audience']['warnings'] = [warning for warning in payload['audience']['warnings'] if '个人资料' not in warning]
    # Optional enhancements only supply separately validated candidates. They
    # never mutate official facts, complete a missing body or control visibility.
    from .enhancement import apply_enhancement
    payload['enhancement'] = apply_enhancement(document, payload, enhancer=enhancer)
    payload['verdict'] = build_verdict(document, payload)
    return make_artifact('analysis', document['notice_id'], document['content_version'], payload,
                         status='complete', input_refs=[_reference(document)], producer=PRODUCER, now=moment)


def personalize(document: dict, profile: dict | None, *, now=None, analysis=None, decision=None) -> dict:
    """Return one unchanged classifier result plus current collector lifecycle."""
    notice = _notice(document)
    moment = as_moment(now) if now is not None else datetime.now(BEIJING)
    if analysis is not None:
        analysis = validate_artifact(analysis, expected_stage='analysis')
        if analysis['notice_id'] != document['notice_id'] or analysis['content_version'] != document['content_version']:
            raise ValueError('analysis通知ID或内容版本不匹配 (content_version)')
    result, _ = _run(notice, profile, moment)
    apply_student_scope(notice, result)
    # Recalculate temporal decisions against current official text/time. Passing
    # a shared analysis is a provenance/version check, not authority to replace
    # current official facts or inject private fields.
    result.update(evaluate_visibility(notice, result, now=moment))
    if decision is not None:
        if (decision['notice_id'], decision['content_version']) != (document['notice_id'], document['content_version']):
            raise ValueError('分类快照与原文版本不匹配')
        admission = decision['admission']
        result['admission'] = {'status': admission, 'reason': decision['reason'], 'evidence': decision['evidence']}
        result['student_category'] = decision['category']
    else:
        # Pre-0009 documents retain their existing read behavior until republished.
        result['admission'] = assess_admission(document['payload'], scope=result.get('student_scope'))
        admission = result['admission']['status']
        verdict = (analysis['payload'].get('verdict') or {}) if analysis else {}
        if (verdict.get('components', {}).get('category') == CATEGORY_VERSION
                and verdict.get('admission') == admission == 'eligible' and verdict.get('category') in CATEGORIES):
            result['student_category'] = verdict['category']
        else:
            result['student_category'] = student_category(document['payload'], admission)
    if admission != 'eligible':
        # 待核与排除都不产生主动推送；是否在列表中出现仍由模块五按展示规则决定。
        result['routing'] = dict(result.get('routing') or {}, notify_eligible=False)
    return result
