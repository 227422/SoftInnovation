"""Extract evidence-backed schedule groups from one already classified document."""
from collections import defaultdict
from datetime import date, datetime, time
import re

from campus_notice.deadlines import BEIJING, extract_deadline
from campus_backend.notice_decisions.cascade import _passages
from campus_backend.notice_decisions.eligibility import _CLOSED, _UNRESOLVED_END, window_for
from campus_backend.notice_decisions.contests import edition_key

from .extraction_api import request_nodes
from .extraction_identity import CLAUSES, HISTORICAL, candidates, group_for


TRIGGER = re.compile(r'报名|征集|选拔|开赛|初赛|复赛|决赛|截稿|提交|赛程|时间安排|延期|调整')
AFTER_EVENT = re.compile(r'获奖名单|拟获奖|公示|喜报|总结|回顾|圆满落幕|颁奖典礼')
STAGES = {
    'registration': r'报名|申请|缴费|征集|截稿|递交|提交|登记|申报|材料',
    'school_round': r'校赛|校级|校内|选拔|遴选',
    'preliminary': r'初赛|预赛|初选|初审', 'semifinal': r'复赛|半决赛',
    'final': r'(?<!半)决赛|总决赛', 'exam': r'考试|认证|考核|测试',
    'other': r'开幕|开赛|答辩|展示|评审|报到|培训|签到|测试|训练',
}
NODE_FIELDS = {'stage', 'stage_type', 'start_at', 'end_at', 'precision', 'passage_index', 'verbatim_quote'}
CN_NUMBER = re.compile(r'([零〇一二两三四五六七八九十]+)(?=[年月日])')
ISO_MINUTE = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::00)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?')


def _published(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(BEIJING).date() if parsed.tzinfo else parsed.date()
    except (ValueError, OverflowError):
        return None


DATE = r'(?:(?:\d{4}年)?\d{1,2}月\d{1,2}日|\d{4}-\d{1,2}-\d{1,2})'
WEEKDAY = r'(?:\s*[（(]\s*(?:周|星期)[一二三四五六日天]\s*[)）])?'
CLOCK = r'(?:\d{1,2}[:：]\d{2}|\d{1,2}[时点](?:\d{1,2}分?)?)'
LINK = r'\s*(?:至|到|[~～—–-])\s*'
POINT = rf'{DATE}{WEEKDAY}(?:\s*{CLOCK})?'
RANGE = re.compile(rf'(?P<start>{POINT}){LINK}(?P<end>{POINT})')
SAME_DAY = re.compile(rf'(?P<date>{DATE})(?P<weekday>{WEEKDAY})\s*(?P<first>{CLOCK}){LINK}'
                      rf'(?P<last>{CLOCK})(?![\d年月日时分:：])')


def _normalized_dates(text):
    text = CN_NUMBER.sub(lambda m: edition_key('第' + m[1] + '届')[1:-1], text)
    text = re.sub(r'(?<=\d)\s+(?=[年月日时分])|(?<=[年月日])\s+(?=\d)', '', text)
    # A single printed date governs both clocks only when they are joined by
    # the printed range delimiter. Preserve the original human citation.
    return SAME_DAY.sub(r'\g<date>\g<weekday> \g<first>至\g<date> \g<last>', text)


def _date_candidates(text, published, now):
    return extract_deadline({'title': text, 'published_at': published.isoformat()}, now)['candidates']


def _range_evidenced(text, published, now, start, end):
    for span in RANGE.finditer(text):
        endpoints = [_date_candidates(span[side], published, now) for side in ('start', 'end')]
        if all(len(points) == 1 for points in endpoints):
            if (endpoints[0][0]['value'], endpoints[1][0]['value']) == (start, end):
                return True
    return False


def _endpoint(raw, precision, *, end, allowed, published):
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError
    if precision == 'date':
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
            raise ValueError
        point = datetime.combine(date.fromisoformat(raw), time(23, 59, 59) if end else time.min, BEIJING)
        key = raw
    else:
        if not ISO_MINUTE.fullmatch(raw):
            raise ValueError
        point = datetime.fromisoformat(raw)
        if point.tzinfo is None:
            point = point.replace(tzinfo=BEIJING)
        point = point.astimezone(BEIJING)
        key = point.isoformat(timespec='seconds')
    if key not in allowed or not -60 <= (point.date() - published).days <= 540:
        raise ValueError
    return point


def _scope(passages, index, quote):
    if type(index) is not int or not 0 <= index < len(passages) or not isinstance(quote, str):
        return None
    quote = quote.strip()
    if not 2 <= len(quote) <= 512 or quote not in passages[index][1] or '〔已隐去〕' in quote or ' … ' in quote:
        return None
    # A bare date excerpt repeated for different tracks has ambiguous provenance.
    fragment = quote.strip('，,。；;！？!?')
    clauses = CLAUSES.split(passages[index][1])
    found = [i for i, clause in enumerate(clauses) if fragment and fragment in clause]
    if len(found) != 1:
        return None
    position = found[0]
    clause = clauses[position]
    if position:
        previous = clauses[position - 1].strip()
        if previous.endswith(('：', ':')) and len(previous) <= 48:
            clause = previous + clause
    return None if HISTORICAL.search(clause) else clause


def _accept(raw, passages, title, ids, published, now, adjudicated_id):
    if not isinstance(raw, dict) or set(raw) != NODE_FIELDS:
        return None
    stage, kind = raw['stage'], raw['stage_type']
    precision, quote = raw['precision'], raw['verbatim_quote']
    clause = _scope(passages, raw['passage_index'], quote)
    if (not clause or not isinstance(stage, str) or not 1 <= len(stage.strip()) <= 64
            or stage not in quote or not isinstance(kind, str) or kind not in STAGES
            or not re.search(STAGES[kind], stage) or precision not in ('date', 'minute')):
        return None
    if kind != 'registration' and re.search(r'(?:报名|提交|缴费)(?:时间)?(?:延期|截止|截至)', clause):
        return None
    normalized = _normalized_dates(quote)
    local_dates = _date_candidates(_normalized_dates(clause), published, now)
    if any(c['role'] == 'department' for c in local_dates):
        return None
    printed = _date_candidates(normalized, published, now)
    allowed = {c['value'] for c in printed if c['value']} & {c['value'] for c in local_dates}
    if len(allowed) > sum(raw[k] is not None for k in ('start_at', 'end_at')):
        return None
    try:
        start, end = [_endpoint(raw[k], precision, end=(k == 'end_at'), allowed=allowed, published=published)
                      for k in ('start_at', 'end_at')]
    except (ValueError, OverflowError):
        return None
    if not (start or end) or (start and end and start > end):
        return None
    if start and end:
        values = [t.date().isoformat() if precision == 'date' else t.isoformat() for t in (start, end)]
        if not _range_evidenced(normalized, published, now, *values):
            return None
    group = group_for(ids, title, clause, (start or end).year, adjudicated_id)
    if group:
        return group, dict(stage=stage, stage_type=kind, start_at=start.isoformat() if start else None,
                           end_at=end.isoformat() if end else None, precision=precision, evidence_quote=quote.strip())
    return None


def _regex(passages, payload, now):
    _, closes, _ = window_for(payload, passages, now)
    if not closes:
        # Module 3 intentionally withholds closes_at for a date without a
        # clock. Accept that case only for a single, explicit student cutoff.
        text = '\n'.join(s for _, s in passages)
        result = extract_deadline({'title': text, 'published_at': payload['published_at']}, now)
        if (result['status'] != 'known' or result['precision'] != 'date'
                or result['warnings'] or _CLOSED.search(text) or _UNRESOLVED_END.search(text)
                or {c['value'] for c in result['candidates']} != {result['value']}):
            return
        quote = result['evidence']
        action = re.search(STAGES['registration'], quote)
        if action:
            for index, (_, passage) in enumerate(passages):
                if quote in passage:
                    yield dict(stage=action[0], stage_type='registration', start_at=None, end_at=result['value'],
                               precision='date', passage_index=index, verbatim_quote=quote)
        return
    # Re-identify the exact clause backing window_for's single student deadline;
    # a decision's cached closes_at alone is insufficient evidence.
    for index, (_, text) in enumerate(passages):
        for clause in CLAUSES.split(text):
            _, local, _ = window_for(payload, [(None, clause)], now)
            action = re.search(STAGES['registration'], clause)
            if local == closes and action and not HISTORICAL.search(clause):
                yield dict(stage=action[0], stage_type='registration', start_at=None, end_at=closes,
                           precision='minute', passage_index=index, verbatim_quote=clause.strip())


def extract_schedule(payload, decision, *, official_ids=(), now=None, transport=None):
    if decision.get('admission') != 'eligible' or decision.get('category') != 'competition':
        return []
    title = payload.get('title') or ''
    if AFTER_EVENT.search(title) or HISTORICAL.search(title):
        return []
    published = _published(payload.get('published_at'))
    if published is None:
        return []
    passages = _passages(payload)
    if not any(TRIGGER.search(text) for _, text in passages):
        return []
    bound = set(official_ids)
    ids = candidates(payload, decision.get('contest_id'), bound)
    if not ids:
        return []
    now = now or datetime.now(BEIJING)
    accepted = defaultdict(list)
    def collect(nodes):
        for raw in nodes:
            result = _accept(raw, passages, title, ids, published, now, decision.get('contest_id'))
            if result:
                group, node = result
                if node not in accepted[group]:
                    accepted[group].append(node)

    collect(request_nodes(passages, transport))
    source = 'live_llm'
    if not accepted:
        source = 'live_regex'
        collect(_regex(passages, payload, now))
        # Regex fallback represents exactly one attributable, unambiguous deadline.
        if sum(map(len, accepted.values())) != 1:
            return []
    groups = []
    for (contest_id, edition, label, track), nodes in accepted.items():
        origin = 'contest_official' if contest_id in bound else 'campus_official'
        rank = 10 if source == 'live_regex' else (20 if origin == 'contest_official' else 30)
        for node in nodes:
            node.update(priority_rank=rank, source_origin=origin, source_notice_id=decision.get('notice_id') or payload.get('notice_id'),
                        source_url=payload.get('source_url'), published_at=payload['published_at'], extracted_at=now.isoformat())
        groups.append(dict(contest_id=contest_id, edition_key=edition, edition_label=label,
                           track_key=track, data_source=source, nodes=nodes))
    return groups
