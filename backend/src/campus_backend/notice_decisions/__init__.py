"""Shared, versioned student admission and four-topic decision for a collected document."""
from datetime import datetime, timezone
import os

from campus_backend.core.artifacts import validate_artifact

from .categories import current_category
from campus_backend.classification.admission import assess_admission
from campus_backend.classification.student_categories import student_category


def _lines(payload):
    lines = [('title', payload.get('title', ''))]
    lines.extend((s['location'], s['text']) for s in payload.get('segments', [])
                 if isinstance(s, dict) and s.get('location') and isinstance(s.get('text'), str))
    if (payload.get('content') and ''.join(payload['content'].split()) not in
            ''.join(''.join(value.split()) for _, value in lines[1:])):
        lines.append((None, payload['content']))
    return lines


def participation_window(payload, now):
    from .eligibility import window_for
    if payload.get('body_status') in ('title_only', 'unavailable', 'restricted', 'login_required'):
        payload = payload | {'segments': [], 'content': ''}
    return window_for(payload, _lines(payload), now)


def topic_backend(backend=None):
    name = backend or os.environ.get('CAMPUS_NOTICE_TOPICS')
    if not name:
        # 未显式配置时：装了本地模型包就用模型，没装才退回规则判定。
        from .local_onnx import default_package
        name = 'local_onnx' if default_package() else 'rules'
    if name not in ('rules', 'local_onnx', 'cascade'):
        raise ValueError('CAMPUS_NOTICE_TOPICS 应为 rules、local_onnx 或 cascade')
    return name


def _readable_payload(document, backend=None):
    payload = document['payload']
    if backend in ('local_onnx', 'cascade') and document['status'] == 'title_only':
        return payload | {'segments': [], 'content': '', 'body_status': 'title_only'}
    if payload.get('body_status') in ('title_only', 'unavailable', 'restricted', 'login_required'):
        return payload | {'segments': [], 'content': ''}
    return payload


def rule_topic(payload):
    admission = assess_admission(payload)
    status = admission['status']
    locations = ['title'] if payload.get('title') else []
    locations.extend(s['location'] for s in payload.get('segments', []) if s.get('location'))
    return status, student_category(payload, status), admission['reason'], list(dict.fromkeys(locations))[:2]


def infer_topics(documents, *, backend=None):
    mode = topic_backend(backend)
    if mode in ('local_onnx', 'cascade'):
        from .local_onnx import readable_input
    results = []
    payloads, indices = [], []
    for index, doc in enumerate(documents):
        validate_artifact(doc, 'document')
        payload = _readable_payload(doc, mode)
        if doc['status'] in ('failed', 'skipped'):
            results.append(('review', None, '原文处理未成功，待核。', []))
        elif mode in ('local_onnx', 'cascade') and not readable_input(payload):
            results.append(('review', None, '原文无法可靠读取，待复核。', []))
        elif ((payload.get('title') or '').strip() in ('', '通知', '公告', '通知公告')
              and not any(text.strip() for _, text in _lines(payload)[1:])):
            results.append(('review', None, '页面没有足以判断事项的正文或标题。',
                            ['title'] if payload.get('title') else []))
        else:
            results.append(None)
            payloads.append(payload)
            indices.append(index)
    if mode == 'cascade' and payloads:
        from .cascade import classify_batch
        predictions = classify_batch(payloads)
    elif mode == 'local_onnx' and payloads:
        from .local_onnx import classify_batch
        predictions = classify_batch(payloads)
    else:
        predictions = [rule_topic(payload) for payload in payloads]
    for index, prediction in zip(indices, predictions, strict=True):
        results[index] = prediction
    return results


def decide_many(documents, *, now=None, policy=None, edition=None, backend=None):
    """Run the same classifier and decision assembly used by the collector."""
    documents = list(documents)
    instant = now or datetime.now(timezone.utc)
    if instant.utcoffset() is None:
        raise ValueError('判定时间必须带时区')
    mode = topic_backend(backend)
    topics = infer_topics(documents, backend=mode)
    return [assemble_decision(doc, topic, now=instant, policy=policy, edition=edition, backend=mode)
            for doc, topic in zip(documents, topics, strict=True)]


def decide(document: dict, *, now=None, policy=None, edition=None, backend=None) -> dict:
    """Produce decision D for one document C, with optional edition-bound policy."""
    return decide_many([document], now=now, policy=policy, edition=edition, backend=backend)[0]


def assemble_decision(document, topic, *, now, policy=None, edition=None, backend=None):
    from .contests import match_contest
    from .eligibility import audience_for, window_for
    payload = _readable_payload(document, backend)
    admission, category, reason, refs = topic
    category = current_category(category)
    result = dict(notice_id=document['notice_id'], content_version=document['content_version'],
                  version=1, admission=admission, category=category, reason=reason, evidence=list(refs),
                  audience=None if admission == 'review' else [], open_state='unknown', closes_at=None,
                  contest_id=None, contest_policy='not_applicable', competition_matches=[])
    if admission != 'eligible':
        return result
    lines = _lines(payload)
    result['audience'], scope_refs = audience_for(payload, lines)
    result['open_state'], result['closes_at'], time_refs = window_for(payload, lines, now)
    if result['audience'] is None:
        result['reason'] += ' 原文资格未能完整对应学校、学院、专业和年级。'
    if category == 'competition':
        contest = match_contest(payload, policy, edition=edition)
        for key in ('contest_id', 'contest_policy', 'competition_matches'):
            result[key] = contest[key]
        result['reason'] += ' ' + contest['reason']
        result['evidence'].extend(contest['evidence'])
    result['evidence'] = list(dict.fromkeys(result['evidence'] + scope_refs + time_refs))
    return result
