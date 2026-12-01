"""判定契约：模块三交给模块四、五和管理端的那一份东西。

八个字段同源同版本，下游不各自重算。类别这一步尚未开始时，category 保持
null，其余字段照常给——空值本身是结论（对象不明、依据不足），不是缺省。
"""
import hashlib
import json

SCHEMA = '1.0'
RULES_VERSION = '1.0.0'
_FIELDS = ('notice_id', 'content_version', 'admission', 'category', 'contest_id',
           'contest_policy', 'competition_matches', 'audience', 'open_state', 'closes_at')


def _digest(verdict):
    body = {key: verdict.get(key) for key in _FIELDS}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def build_verdict(document, payload, *, previous=None, category=None, contest=None):
    """组装判定。`previous` 是同一条原文上一次的判定，用于递增版本号。

    类别尚未判定时传 None；类别落地后由调用方传入，其余字段无需改动。
    """
    admission = (payload.get('admission') or {}).get('status')
    eligible = admission == 'eligible'
    hint = contest if contest is not None else payload.get('contest_hint') or {}
    matches = hint.get('matches') if hint.get('contest_id') else []
    verdict = {
        'schema_version': SCHEMA,
        'notice_id': document['notice_id'],
        'content_version': document['content_version'],
        'admission': admission,
        'category': category,
        'contest_id': hint.get('contest_id') if category == 'competition' else None,
        'contest_policy': (hint.get('policy') or 'not_applicable') if category == 'competition' else 'not_applicable',
        # 非竞赛、认定未核或未匹配均为空数组。
        'competition_matches': list(matches or []) if category == 'competition' else [],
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
        'category': None,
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
    if verdict['category'] is None:
        parts.append('六类判定尚未接入')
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
