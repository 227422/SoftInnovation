"""模块三的版本化判定，供分类、阅读和维护工具使用。"""
import hashlib
import json

from .student_categories import CATEGORIES, CATEGORY_VERSION, student_category

SCHEMA = '1.1'
RULES_VERSION = '1.1.0'
_FIELDS = ('notice_id', 'content_version', 'admission', 'category', 'contest_id',
           'contest_policy', 'competition_matches', 'audience', 'open_state', 'closes_at')


def _digest(verdict):
    body = {key: verdict.get(key) for key in _FIELDS}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def build_verdict(document, payload, *, previous=None, category=None, contest=None):
    """组装判定。`previous` 是同一条原文上一次的判定，用于递增版本号。

    准入通过后才按本条原文判断主类。
    """
    admission = (payload.get('admission') or {}).get('status')
    eligible = admission == 'eligible'
    hint = contest if contest is not None else payload.get('contest_hint') or {}
    if not eligible:
        category = None
    elif category is None:
        category = student_category(document['payload'], admission, hint)
    elif category not in CATEGORIES:
        raise ValueError(f'unsupported student category: {category}')
    contest_id = hint.get('contest_id') if category == 'competition' else None
    policy = 'not_applicable'
    if category == 'competition':
        policy = 'confirmed' if contest_id and hint.get('policy') == 'confirmed' else 'unverified'
    verdict = {
        'schema_version': SCHEMA,
        'notice_id': document['notice_id'],
        'content_version': document['content_version'],
        'admission': admission,
        'category': category,
        'contest_id': contest_id,
        'contest_policy': policy,
        # 非竞赛、认定未核或未匹配均为空数组。
        'competition_matches': list(hint.get('matches') or []) if policy == 'confirmed' else [],
        'audience': (payload.get('audience_scope') or {}).get('audience') if eligible else None,
        'open_state': (payload.get('opening') or {}).get('state', 'unknown'),
        'closes_at': (payload.get('opening') or {}).get('closes_at'),
    }
    verdict['reason'] = _reason(verdict, payload, eligible)
    verdict['evidence'] = _evidence(payload, eligible)
    verdict['digest'] = _digest(verdict)
    verdict['version'] = 1
    if previous and previous.get('digest') != verdict['digest']:
        verdict['version'] = int(previous.get('version') or 0) + 1
    elif previous:
        verdict['version'] = int(previous.get('version') or 1)
    verdict['components'] = {
        'verdict': RULES_VERSION,
        'admission': (payload.get('admission') or {}).get('rules_version'),
        'opening': (payload.get('opening') or {}).get('rules_version'),
        'audience': (payload.get('audience_scope') or {}).get('rules_version'),
        'competitions': hint.get('table_version'),
        'category': CATEGORY_VERSION,
    }
    return verdict


def _reason(verdict, payload, eligible):
    parts = []
    admission = payload.get('admission') or {}
    if admission.get('status'):
        parts.append(f'准入 {admission["status"]}：{admission.get("reason") or ""}'.strip('：'))
    if not eligible:
        parts.append('非学生可用，不提供类别与对象判定')
        return '；'.join(part for part in parts if part)
    parts.append(f'学生通知主类 {verdict["category"]}')
    scope = payload.get('audience_scope') or {}
    if verdict['audience'] is None:
        parts.append(f'对象不明：{scope.get("reason") or "未取得"}')
    opening = payload.get('opening') or {}
    parts.append(f'开放状态 {verdict["open_state"]}：{opening.get("reason") or ""}'.strip('：'))
    return '；'.join(part for part in parts if part)


def _quote(text, source):
    flat = ' '.join(str(text).split())[:40]
    return f'title:{flat}' if source == 'title' else f'html:body:{flat}'


def _evidence(payload, eligible):
    refs = []
    admission = payload.get('admission') or {}
    for item in admission.get('evidence') or []:
        if item.get('quote'):
            refs.append(_quote(item['quote'], item.get('source')))
    if eligible:
        opening = payload.get('opening') or {}
        if opening.get('evidence'):
            refs.append(_quote(opening['evidence'], 'content'))
        scope = payload.get('audience_scope') or {}
        for group in scope.get('groups') or []:
            text = f'{group.get("college") or ""}{group.get("audience") or ""}'
            if text:
                refs.append(_quote(text, 'content'))
    if not refs:
        refs.append('title')
    return list(dict.fromkeys(refs))[:6]
