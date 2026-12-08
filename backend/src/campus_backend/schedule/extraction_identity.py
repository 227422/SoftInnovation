"""Resolve each quoted stage against the source text, including shared notices."""
import re

from campus_backend.notice_decisions.contests import CONTESTS, _editions, _normalize, edition_key, match_contest_whitelist


# These families publish combined notices. Membership is established independently
# of a stage marker: e.g. "A类" on its own cannot identify the outsourcing contest.
SIBLINGS = (
    {'C10': r'企业命题|(?<![a-z])A\s*类', 'C11': r'创业实践|(?<![a-z])B\s*类'},
    {'A11': r'作品赛|作品类', 'A12': r'创新实践|实践能力|CTF|攻防'},
    {'A08': r'中南大学(?:大学生)?软件创新|校级|校赛|校内',
     'A09': r'全国大学生软件创新|国赛|全国赛'},
    {'C06': r'大挑|课外学术科技作品', 'C07': r'小挑|创业计划'},
    {'AS05': r'大数据挑战赛', 'AS06': r'天梯赛|GPLT', 'AS07': r'网络技术|移动应用|AIGC|人工智能创意|AI\s*创意'},
)
TRACKS = {
    'C15': {'indoor': '室内', 'outdoor': '室外'},
    'N09': {'national': r'国赛|全国(?:大学生)?物联网设计', 'campus_creative': r'校(?:内|级)?创意赛|物联网创意赛'},
    'AS07': {'network': '网络技术', 'mobile': '移动应用', 'aigc': 'AIGC', 'ai_creative': r'人工智能创意|AI\s*创意'},
}
NUMBER = r'[0-9零〇一二两三四五六七八九十百]{1,8}'
SESSION = re.compile(rf'第\s*({NUMBER})\s*次')
EDITION = re.compile(rf'第\s*({NUMBER})\s*届')
HISTORICAL = re.compile(r'往[届年]|历届|上[届年]|去年|历史回顾|已取消|取消(?:本届|本次|报名|比赛)|不包括|不涉及|无关')
CLAUSES = re.compile(r'[。；;！!？?\n，,、]+')


def candidates(payload, contest_id, official_ids):
    if contest_id is not None and contest_id not in CONTESTS:
        return set()
    bound = set(official_ids).intersection(CONTESTS)
    if bound:
        # An unrelated adjudicated contest cannot authenticate a shared source.
        if contest_id and contest_id not in bound:
            return set()
        return bound
    result = {contest_id} if contest_id else set()
    for siblings in SIBLINGS:
        catalog = {key: CONTESTS[key] for key in siblings if key in CONTESTS}
        if (contest_id is None or contest_id in catalog) and match_contest_whitelist(payload, catalog):
            result.update(catalog)
    return result


def _hits(patterns, text):
    return {key for key, pattern in patterns.items() if re.search(pattern, EDITION.sub('', text), re.I)}


def _one(values):
    return next(iter(values)) if len(values) == 1 else None


def _scoped(patterns, clause, title):
    return _one(_hits(patterns, clause) or _hits(patterns, title))


def _ordinal(pattern, clause, title):
    originals = pattern.findall(clause) or pattern.findall(title)
    return _one({edition_key(f'第{n}届') for n in originals})


def group_for(candidates, title, clause, printed_year, adjudicated_id):
    if HISTORICAL.search(clause):
        return None
    # An official site's registry binding narrows the search. A different
    # named event in this clause, or in its only subject heading, takes precedence.
    def named_in(text):
        normalized = _normalize(EDITION.sub('', text))
        return {key for key, rule in CONTESTS.items() if re.search(rule.name, normalized)}
    named = named_in(clause) or named_in(title)
    if named and not named.intersection(candidates):
        return None
    resolved = set(candidates)
    for family in SIBLINGS:
        members = resolved.intersection(family)
        if not members:
            continue
        match = _scoped(family, clause, title)
        resolved.difference_update(members)
        if match in members:
            resolved.add(match)
    contest_id = _one(resolved)
    if not contest_id:
        return None
    # A shared source and an "A类" group marker alone identify no contest.
    subject = {'title': title, 'content': clause}
    software_family = contest_id in ('A08', 'A09') and '软件创新大赛' in title + clause
    if (contest_id != adjudicated_id and contest_id not in named and not software_family
            and not match_contest_whitelist(subject, {contest_id: CONTESTS[contest_id]})):
        return None
    if contest_id == 'A12' and '长城杯' in clause + title and '全国大学生信息安全竞赛' not in clause + title:
        return None
    if contest_id == 'A16':
        number = _ordinal(SESSION, clause, title)
        if number is None or re.search('CCSP', clause + title, re.I):
            return None
        session = number[:-1] + '次'
        return contest_id, session, session, session

    track = _scoped(TRACKS[contest_id], clause, title) if contest_id in TRACKS else 'default'
    if track is None:
        return None
    # The notice classifier already resolves ordinals before, inside, or after
    # a named event. Joint headlines can thus have one edition per contest.
    attached = _editions([('', _normalize(title))], CONTESTS[contest_id].name)
    ordinals = {value for value in attached if value.startswith('第')}
    if EDITION.search(clause):
        ordinal = _ordinal(EDITION, clause, '')
        if not ordinal or (ordinals and ordinal not in ordinals):
            return None
    else:
        ordinal = _one(ordinals) if ordinals else _ordinal(EDITION, '', title)
    if EDITION.search(title) and not ordinal:
        return None
    # Event year in the headline takes precedence over a January deadline for
    # a December announcement. Without an edition use the evidenced date year.
    years = set(re.findall(r'(?<!\d)((?:19|20)\d{2})\s*年(?!\s*\d+月)', title))
    if len(years) > 1:
        return None
    year = _one(years) or str(printed_year)
    return contest_id, ordinal or year, year + '年' + (ordinal or ''), track
