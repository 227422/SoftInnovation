"""Match competition notices to CSU's active catalog and independently verified edition policy."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
import unicodedata
from urllib.parse import urlsplit

from campus_backend.schedule.catalog import competitions, matching_rule


@dataclass(frozen=True)
class Contest:
    name: str
    q4: tuple[str, str, str]
    # Each expression is a required stage or track qualifier.
    qualifiers: tuple[str, ...] = ()
    other_tracks: str = ''


YES = '纳入'
NO = '不纳入'


def _catalog_contest(entry) -> Contest:
    matching = matching_rule(entry)
    categories = entry['categories']
    return Contest(
        matching['family'],
        (YES if 'benefit' in categories else NO,
         YES if 'professional' in categories else NO,
         YES if 'broad' in categories else NO),
        matching['qualifiers'],
        matching['other_tracks'],
    )


CONTESTS = {entry['contest_id']: _catalog_contest(entry) for entry in competitions()}

TECH_TRACK = re.compile(
    r'(?:技术|软件(?:应用与开发|开发|设计)?|人工智能|大数据|物联网|机器视觉|嵌入式|芯片(?:设计|应用|验证)|'
    r'算法|机器人技术|智能网联汽车(?:设计)?|新一代信息技术)(?:类)?(?:赛道|赛项|组别|方向|组|命题|项目)'
)
BACKGROUND = re.compile(
    r'去年|往届|历届|上届|上年度|历史上|以往|不含|不设|不包含|不开设|不接受|暂停|另行通知|不适用|非技术赛道|'
    r'积累经验|选拔.{0,8}参加|为参加.{0,35}做准备'
)
ORDINAL = r'第[零〇一二两三四五六七八九十百\d]+届'
EDITION = re.compile(rf'{ORDINAL}|(?<!\d)20\d{{2}}(?:[-—–至/]20\d{{2}})?(?:年度|年)?(?!\d)')
BASIS = {'comprehensive_assessment': '综测', 'postgrad_recommendation': '推免'}


def _normalize(text):
    return re.sub(r"""[\s“”‘’「」《》"']+""", '', unicodedata.normalize('NFKC', text)).casefold()


def _alias_pattern(alias):
    alias = _normalize(alias)
    prefix = r'(?<![a-z])' if re.match('[a-z]', alias) else ''
    suffix = r'(?![a-z])' if re.search('[a-z]$', alias) else ''
    return prefix + re.escape(alias) + suffix


def _whitelist_aliases():
    # A catalog for another college may use different IDs for the same family.
    aliases_by_family = {}
    for entry in competitions():
        contest_id = entry['contest_id']
        family = CONTESTS[contest_id].name
        matching = entry['matching']
        patterns = aliases_by_family.setdefault(family, set())
        if contest_id in ('C18', 'C19'):
            # The audited family already includes each alias with its context boundary.
            continue
        patterns.update(_alias_pattern(alias) for alias in matching['whitelist_aliases'])
        patterns.add(matching['family_regex'])
    return aliases_by_family


WHITELIST_ALIASES = _whitelist_aliases()
WHITELIST_HISTORY = re.compile(r'去年|往届|历届|上届|上年度|历史上|以往|往年|上学年')
WHITELIST_CLAUSE = re.compile(r'[，,。；;！!？?\n—–]+')
WHITELIST_RELATION_BREAK = re.compile(r'但(?:是)?|而是|而(?!非)')
WHITELIST_RELATION = re.compile(
    r'(?P<denied>(?:不|未)(?:包含|包括|含|涉及|属于|是)|并非|而非)|包含|包括|涉及|属于|是'
)
WHITELIST_DENIED_AFTER = re.compile(
    r'(?:(?:的)?(?:报名|赛事|竞赛|活动))?'
    r'(?:(?:与|和|跟)(?:本次|此次|本轮)(?:活动|报名|赛事|竞赛|通知))?'
    r'(?:(?:完全|毫)?无关|没有关系|无(?:直接)?关系|'
    r'不在(?:本次|此次|本轮).{0,12}(?:范围|之列))'
)


def _whitelist_denied(sentence, name, start, end):
    """Negation applies to this mention; a contrast or a new relation resets it."""
    before = WHITELIST_RELATION_BREAK.split(sentence[start:name.start()])[-1]
    after = WHITELIST_RELATION_BREAK.split(sentence[name.end():end])[0]
    relations = list(WHITELIST_RELATION.finditer(before))
    return bool((relations and relations[-1].group('denied'))
                or WHITELIST_DENIED_AFTER.match(after))


def _whitelist_historical(sentence, name, start, end):
    """Current registration may cite old works; a historical event is still inert."""
    if not WHITELIST_HISTORY.search(sentence, start, end):
        return False
    before, after = sentence[start:name.start()], sentence[name.end():end]
    if WHITELIST_HISTORY.search(before):
        return True
    current = r'(?:本届|本次|当届)(?:赛事|竞赛)?'
    registering = (re.search(rf'{current}(?:的)?$', before) and re.match(r'(?:的)?报名', after)
                   or re.match(rf'(?:的)?{current}(?:的)?报名', after))
    return not registering


def match_contest_whitelist(payload: dict, catalog: Mapping[str, Contest]) -> bool:
    """Match this college's event families, independently of strict recognition.

    A historical mention cannot admit a notice, but history in a separate clause
    does not erase a current event name. Unreadable bodies supply no evidence.
    """
    texts = [payload.get('title') or '']
    if payload.get('body_status') not in ('title_only', 'unavailable', 'restricted', 'login_required'):
        texts.append(payload.get('content') or '')
        texts.extend(segment.get('text') or '' for segment in payload.get('segments') or [])
    families = {rule.name for rule in catalog.values()}
    if not families:
        return False
    names = families.union(*(WHITELIST_ALIASES.get(family, ()) for family in families))
    # One longest-first scan prevents a short alias from retrying a denied full name.
    longest_first = sorted(names, key=lambda name: (-len(name), name))
    pattern = re.compile('|'.join(f'(?:{name})' for name in longest_first))
    for text in texts:
        # Split before normalizing so a line break remains a context boundary.
        for sentence in re.split(r'[。；;！!？?\n]+', text):
            sentence = EDITION.sub('', _normalize(sentence))
            for name in pattern.finditer(sentence):
                before = list(WHITELIST_CLAUSE.finditer(sentence, 0, name.start()))
                after = WHITELIST_CLAUSE.search(sentence, name.end())
                start = before[-1].end() if before else 0
                end = after.start() if after else len(sentence)
                if before:
                    previous = before[-2].end() if len(before) > 1 else 0
                    prefix = sentence[previous:before[-1].start()]
                    # A detached time phrase ("去年，…") still modifies this clause.
                    if re.fullmatch(rf'(?:在|于)?(?:{WHITELIST_HISTORY.pattern})(?:中|时)?', prefix):
                        start = previous
                if (not _whitelist_historical(sentence, name, start, end)
                        and not _whitelist_denied(sentence, name, start, end)):
                    return True
    return False


def edition_key(value: str) -> str:
    """Canonical policy key shared by storage and text matching; ordinals retain 第…届."""
    value = _normalize(value)
    if re.fullmatch(ORDINAL, value):
        digits = '零一二三四五六七八九'
        number = value[1:-1].replace('两', '二').replace('〇', '零')
        if number.isdigit():
            return f'第{int(number)}届'
        if '十' in number or '百' in number:
            total = digit = 0
            for ch in number:
                if ch in digits:
                    digit = digits.index(ch)
                elif ch in '十百':
                    total += (digit or 1) * (10 if ch == '十' else 100)
                    digit = 0
            return f'第{total + digit}届'
        return '第' + ''.join(str(digits.index(c)) for c in number) + '届'
    return re.sub(r'[-—–至/]', '-', value.removesuffix('年度').removesuffix('年'))


def _parts(payload):
    title = ('title', _normalize(payload.get('title') or ''))
    segments = [(s.get('location'), s.get('text') or '') for s in payload.get('segments') or []]
    content = payload.get('content') or ''
    # Content may include text from multiple attachments. Prefer attributable segments.
    if content and not any(content == text for _, text in segments):
        segments.append((None, content))
    parts = []
    for location, text in segments:
        for sentence in re.split(r'[。；;！!？?\n]+', text):
            sentence = _normalize(sentence)
            if sentence and not BACKGROUND.search(sentence):
                parts.append((location, sentence))
    return title, parts


def _families(parts):
    return {rule.name for rule in CONTESTS.values() for _, text in parts
            if re.search(rule.name, re.sub(ORDINAL, '', text))}


def _editions(parts, family):
    """Use only edition designations attached to the named event, excluding calendar deadlines."""
    editions = set()
    for _, text in parts:
        for token in EDITION.finditer(text):
            before, after = text[:token.start()], text[token.end():]
            if re.match(r'\d{1,2}月', after):
                continue
            # An edition can precede/follow the name or interrupt it.
            start = len(before.rstrip('(-（·'))
            end = len(before) + len(after) - len(after.lstrip(')）·-'))
            for name in re.finditer(family, before + after):
                if name.start() <= end and start <= name.end():
                    editions.add(edition_key(token.group()))
    return editions


def is_known_contest(contest_id) -> bool:
    return isinstance(contest_id, str) and contest_id in CONTESTS


def _official_url(value):
    try:
        url = urlsplit(value)
        host = url.hostname or ''
        return (url.scheme in ('http', 'https') and url.username is None
                and (host == 'csu.edu.cn' or host.endswith('.csu.edu.cn')))
    except (TypeError, ValueError):
        return False


def validate_policy(record: dict) -> None:
    """Validate one module 7 policy record; storage owns expected_version checking."""
    if not isinstance(record, Mapping) or not is_known_contest(record.get('contest_id')):
        raise ValueError('赛事编号不在竞赛主表中。')
    if not all(isinstance(record.get(k), str) and record[k].strip() for k in ('edition', 'reason')):
        raise ValueError('须填写届次及认定或待核原因。')
    if record.get('policy_status') not in ('confirmed', 'unverified'):
        raise ValueError('认定状态无效。')
    basis, source = record.get('basis'), record.get('source_url')
    if basis is not None and (not isinstance(basis, str) or basis not in BASIS):
        raise ValueError('认定依据须为综测或推免。')
    if source is not None and (not isinstance(source, str) or not _official_url(source)):
        raise ValueError('政策出处须为中南大学官网链接。')
    if record['policy_status'] == 'confirmed':
        if not basis or not source:
            raise ValueError('确认认定须提供依据和官网出处。')
        reason = record['reason']
        if not all(re.search(part, reason) for part in (
            '赛|组别|项目|全部|全项', '奖|名次|名列|金牌|银牌|铜牌|等级|等第|等次|前.{1,4}名',
            '人|队|成员|位|选手|学生|作者|参赛者|参与者|排名|名额',
        )):
            raise ValueError('确认原因须说明适用赛道、奖等和人员条件。')


def _applies(record, parts):
    try:
        validate_policy(record)
    except ValueError:
        return False
    if record['policy_status'] != 'confirmed':
        return False
    # If the policy narrows a workbook entry, require the named track in this notice.
    reason = _normalize(record['reason'])
    tracks = re.findall(r'(?:仅限|仅适用于|只限|适用于|仅认定)([^,，。；;：:]{1,24}?(?:赛道|赛项|赛区|组别))', reason)
    tracks += TECH_TRACK.findall(reason)
    general = {'该赛道', '本赛道', '本届该赛道', '本届赛道', '上述赛道', '本表赛道',
               '全部赛道', '所有赛道', '各赛道'}
    for track in set(tracks).difference(general):
        if track == '技术赛道':
            if not any(TECH_TRACK.search(text) for _, text in parts):
                return False
        elif not any(track in text for _, text in parts):
            return False
    return True


def _recognized(result, rule, parts, policy, edition, *, reviewed=False):
    observed = _editions(parts, rule.name)
    if reviewed:
        # The maintainer can resolve an unfamiliar event name. Its printed year
        # still constrains the binding. Ignore deadline dates and class years.
        if not re.search(rule.name, parts[0][1]):
            alias = r'[^，,。；;：:年月日届级\d]{0,30}(?:竞赛|大赛|比赛|挑战赛|联赛|邀请赛|杯)'
            observed.update(_editions(parts[:1], alias))
        for _, text in parts:
            for token in re.finditer(rf'(?:赛事届次|竞赛届次|举办届次|参赛届次)[:：为]({EDITION.pattern})', text):
                observed.add(edition_key(token[1]))
    if edition:
        key = edition_key(edition)
        comparable = {e for e in observed if e.startswith('第') == key.startswith('第')}
        if comparable and comparable != {key}:
            return
        observed.add(key)
    # Multiple event years or ordinals in the subject leave the edition ambiguous.
    if any(sum(e.startswith('第') == ordinal for e in observed) > 1 for ordinal in (True, False)):
        return
    records = [policy] if isinstance(policy, Mapping) else (policy or ())
    current = [r for r in records if r.get('contest_id') == result['contest_id'] and _applies(r, parts)
               and edition_key(r['edition']) in observed]
    if not current:
        return
    result['competition_matches'] = [value for value, mark in zip(('benefit', 'professional', 'broad'), rule.q4)
                                     if mark == YES]
    result['contest_policy'] = 'confirmed'
    for record in current:
        result['evidence'].append(record['source_url'])
    result['reason'] = '；'.join(dict.fromkeys(f"本届{BASIS[r['basis']]}认定：{r['reason']}" for r in current))


def _has_other_track(rule, title, parts):
    # A specific headline outweighs background introductions to all tracks in attachments.
    track_parts = [title] if all(re.search(q, title[1]) for q in rule.qualifiers) else parts
    return bool(rule.other_tracks and any(re.search(rule.other_tracks, s) for _, s in track_parts))


def match_contest(payload: dict, policy=None, *, edition: str | None = None,
                  reviewed_id: str | None = None) -> dict:
    """Read a module 2 competition payload plus current module 7 policy record(s).

    A maintainer may resolve the identity or edition of this specific document version.
    A reviewed identity does not supply policy, override a known conflict, or unlock Q4.
    """
    title, body = _parts(payload)
    result = dict(contest_id=None, contest_policy='unverified', competition_matches=[],
                  reason='未能唯一匹配主表赛事与赛道。', evidence=[])
    families = _families([title]) or _families(body)
    if reviewed_id is not None:
        if not is_known_contest(reviewed_id):
            raise ValueError('人工复核赛事编号不在竞赛主表中。')
        family = CONTESTS[reviewed_id].name
        if families and families != {family}:
            return result
    elif len(families) == 1:
        family = next(iter(families))
    else:
        return result
    # A named headline identifies the subject. Ignore other events mentioned in its body.
    parts = [title] + [part for part in body if _families([part]) <= {family}]
    identified = []
    for contest_id, rule in CONTESTS.items():
        if rule.name not in families:
            continue
        if _has_other_track(rule, title, parts):
            continue
        name_at = next(loc for loc, s in parts if re.search(family, re.sub(ORDINAL, '', s)))
        locations = [name_at]
        for qualifier in rule.qualifiers:
            found = next(((loc, s) for loc, s in parts if re.search(qualifier, s)), None)
            if not found:
                break
            locations.append(found[0])
        else:
            identified.append((contest_id, locations))
    if reviewed_id and not identified and not _has_other_track(CONTESTS[reviewed_id], title, parts):
        identified.append((reviewed_id, []))
    if len(identified) != 1 or (reviewed_id is not None and identified[0][0] != reviewed_id):
        return result
    contest_id, result['evidence'] = identified[0]
    result.update(contest_id=contest_id, reason='已匹配主表赛事与赛道，本届政策待核。')
    _recognized(result, CONTESTS[contest_id], parts, policy, edition, reviewed=reviewed_id is not None)
    result['evidence'] = list(dict.fromkeys(loc for loc in result['evidence'] if loc))
    return result
