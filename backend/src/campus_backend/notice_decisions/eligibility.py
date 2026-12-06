"""Translate explicit participation clauses into the module 4/5 identity and time fields."""
import re
from datetime import date, datetime
from functools import cache

from campus_notice.deadlines import BEIJING, extract_deadline
from campus_backend.catalog.seed import load_seed
from .audience import ADMISSION_YEAR, GRADE, admission_year_values, grade_values


@cache
def _directory(*, include_source_units=False):
    catalog = load_seed()
    colleges = {c['name']: c['id'] for c in catalog['colleges']}
    if include_source_units:
        from campus_backend.sources.service import load_registry
        # Internal visibility also recognizes teaching units not selectable in
        # the undergraduate profile catalog, without adding wire audience IDs.
        for unit in load_registry()['units']:
            if unit['unit_type'] == 'education':
                colleges.setdefault(unit['name'], unit['unit_id'])
    return colleges, catalog['majors']


_STUDENTS = re.compile(r'(?:全日制|在校|在读|全体|所有|普通)*'
                       r'(?:本科学生|本科生|大学生|学生|同学)')
_IDENTITY_MODIFIERS = re.compile(r'^(?:(?:全日制|在校|在读|全体|所有|普通|本科)\s*)+')
_TARGET = re.compile(r'面向|仅限|只限|限于|(?:报名|参赛|招募|申请|参与|参加)?对象[为是：:]')
_RESTRICTIONS = re.compile(
    r'除外|除(?!夕).{1,20}外|不得(?:参加|报名|申请)|不能(?:参加|报名|申请)|'
    r'仅限|只限|限于|另须|还须|(?:申请人|参赛者|学生|选手|报名者|报名人员)(?:还|另|均)?(?:须|必须|需具备)|'
    r'(?:报名|参赛|申请|资格)条件[：:]|详见附件.{0,10}(?:资格|对象)|'
    r'(?:报名|参赛|申请)(?:资格|对象).{0,8}(?:见|参照)附件|'
    r'(?:仅面向|限报)|(?:须|需)(?:已|获得|符合|通过|具备)|(?:仅|只)(?:允许|接受)|'
    r'\d{4}届|应届|往届|毕业班|本科毕业生|研究生专场|'
    r'(?:报名|参赛|申请|资格|选拔|遴选)条件|(?:参赛|报名|申请)资格.{0,12}附件|'
    r'(?:资格|条件|要求).{0,8}(?:另行|详见附件)|(?:应|需要|必须)(?:具有|具备|通过|取得)|'
    r'方可(?:参加|申请|报名|参赛)|仅有.{0,20}(?:可|能)|成绩排名|不得跨|不能跨'
)
_OPEN = re.compile(r'(?:现|正在|长期|常年|随时|即日起)(?:起|可|接受|受理|开放|开始|进行|向学生开放|对外开放)*'
                   r'(?:报名|申请|招募|选课|提交申请)|(?:报名|申请)(?:通道)?(?:现已开放|正在进行|长期开放)')
_CLOSED = re.compile(r'(?:报名|申报|申请|提交|征集|赛事|比赛|活动)(?:工作)?(?:现|均)?已(?:经)?(?:结束|截止|关闭|终止|取消)'
                     r'|(?:停止|取消)(?:本次|本届)?(?:报名|申报|活动)')
_NOT_STARTED = re.compile(
    r'(?:尚|还|暂)未(?:开始|开放)|暂时关闭|暂停(?:报名|受理|申请)|暂缓报名|暂不(?:接受|开放)|'
    r'即将(?:开始|开放)|(?:拟|计划|将)(?:于|在).{0,26}(?:开放|启动|开始)(?:报名|申请)?|'
    r'(?:报名|申请)(?:时间|开始|开放)(?:为|自|从|于|[：:])?\s*\d.{0,32}(?:起|开始|至|到|[～~—])'
)
_POINT = (r'(?:(?:\d{4}年)?\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2})'
          r'(?:\s*(?:上午|下午|晚上|中午)?\s*\d{1,2}(?:[:：]\d{2}|[时点](?:\d{1,2}分?)?))?')
_ACTION = r'(?:报名|申报|申请|选课|登记)'
_WINDOW = re.compile(rf'{_ACTION}(?:时间|期间|通道)?(?:为|自|从|[：:])?\s*'
                     rf'(?P<start>{_POINT})\s*(?:起)?(?:至|到|[～~—])\s*(?P<end>{_POINT})')
_START = re.compile(rf'{_ACTION}(?:时间|通道|窗口)?(?:将于|自|从|于|[：:])?\s*'
                    rf'(?P<after>{_POINT})\s*(?:起|开始|开放)|'
                    rf'(?P<before>{_POINT})\s*(?:起|开始|开放)+(?:接受)?{_ACTION}')
_HISTORICAL = re.compile(r'去年|上届|往届(?:大赛|比赛|活动|赛事)|上一年度|上年度')
_DEPARTMENT_WINDOW = re.compile(
    rf'(?:各学院|各单位|各部门|教务处|辅导员|学院)(?:的|汇总|统一|审核|上报|推荐|报送|开始|现|长期|受理|接受)*{_ACTION}'
)
_UNRESOLVED_END = re.compile(r'(?:截止|截至).{0,16}(?:待定|另行|待通知|待明确|见附件|尚未|暂未)')


def _parse_group(phrase, school_id, *, partial=False):
    """Only consume an entire positive identity expression. Leftover qualifiers matter."""
    phrase = phrase.strip()
    if partial:
        phrase = _IDENTITY_MODIFIERS.sub('', phrase)
    all_school = bool(re.match(r'(?:中南大学|本校|我校|全校)', phrase))
    phrase = re.sub(r'^(?:中南大学|本校|我校|全校)+(?:范围内)?', '', phrase)
    if partial:
        phrase = _IDENTITY_MODIFIERS.sub('', phrase)
    colleges, majors = _directory(include_source_units=partial)
    college_ids, major_ids = [], []
    for name, cid in colleges.items():
        if phrase.startswith(name):
            if partial and re.match(r'(?:以外|之外|除外)', phrase[len(name):]):
                break
            college_ids.append(cid)
            phrase = phrase[len(name):]
            break
    if partial:
        phrase = _IDENTITY_MODIFIERS.sub('', phrase)
    if '专业' in phrase:
        name, phrase = phrase.split('专业', 1)
        matches = [m for m in majors if m["name"] == name and
                   (not college_ids or m["college_id"] in college_ids)]
        if len(matches) != 1 or partial and re.match(r'(?:以外|之外|除外)', phrase):
            if not partial:
                return None
            # A failed major parse must not turn later words into constraints.
            phrase = ''
        else:
            major_ids.append(matches[0]["id"])
    if partial:
        # Only read positive tokens at the front. "非2024级" and qualifiers
        # buried inside unknown prose are not affirmative admission constraints.
        positive = ''
        remaining = phrase
        while True:
            # These familiar student modifiers add no known identity dimension;
            # skip only this positive prefix, never arbitrary or negating prose.
            remaining = _IDENTITY_MODIFIERS.sub('', remaining)
            match = GRADE.match(remaining) or ADMISSION_YEAR.match(remaining)
            if match is None:
                break
            positive += match[0]
            remaining = remaining[match.end():].lstrip(' 、及和与')
        grades, admission_years = grade_values(positive), admission_year_values(positive)
    else:
        grades, admission_years = grade_values(phrase), admission_year_values(phrase)
    phrase = ADMISSION_YEAR.sub('', GRADE.sub('', phrase)).strip('、及和与')
    if not (all_school or college_ids or major_ids or grades or admission_years) or not _STUDENTS.fullmatch(phrase):
        if not partial:
            return None
    result = dict(school_id=school_id, college_ids=college_ids, major_ids=major_ids,
                  grades=grades, admission_years=admission_years)
    if partial:
        result['_identity_unknown'] = True
    return result


def _intersect(previous, declared):
    """Distinct declarations constrain the same student. Only explicit 或 creates alternatives."""
    if not previous:
        return declared
    combined = []
    for left in previous:
        for right in declared:
            group = {'school_id': left['school_id']}
            for field in ('college_ids', 'major_ids', 'grades', 'admission_years'):
                first, second = left[field], right[field]
                if first and second:
                    common = sorted(set(first).intersection(second))
                    if not common:
                        break
                    group[field] = common
                else:
                    group[field] = first or second
            else:
                if left.get('_identity_unknown') or right.get('_identity_unknown'):
                    group['_identity_unknown'] = True
                if group not in combined:
                    combined.append(group)
    return combined


def _audience_for(payload, lines, *, partial=False):
    groups, refs = [], []
    school_id = payload.get('school_id')
    if school_id != 'csu':
        return None, []
    for location, text in lines:
        for clause in re.split(r'[，,。；;！？!?\n]', text):
            matches = list(_TARGET.finditer(clause))
            ref = [location] if location else []
            if not partial and (_RESTRICTIONS.search(_TARGET.sub('', clause)) or len(matches) > 1):
                return None, ref
            alternate = partial and bool(re.match(r'^\s*(?:或者|或)', clause))
            if matches:
                phrase = clause[matches[0].end():].strip(' ：:')
            elif alternate:
                phrase = re.sub(r'^\s*(?:或者|或)', '', clause).strip()
            elif re.search(r'(?:均可|皆可)(?:参加|报名|申请)$', clause):
                phrase = clause.strip()
            else:
                continue
            phrase = re.sub(r'(?:均可|皆可|可以|可)?(?:参加|报名|申请)(?:本次活动)?$', '', phrase)
            declared = []
            for option in re.split(r'或者|或', phrase):
                if partial:
                    option = re.sub(r'^\s*(?:' + _TARGET.pattern + ')', '', option).strip(' ：:')
                group = _parse_group(option, school_id, partial=partial)
                if group is None:
                    return None, ref
                if group not in declared:
                    declared.append(group)
            groups = groups + declared if alternate else _intersect(groups, declared)
            if not groups:
                return ([] if partial else None), ref
            if location and location not in refs:
                refs.append(location)
    return groups or None, refs


def audience_for(payload, lines):
    """Public Decision scope: incomplete declarations remain null."""
    return _audience_for(payload, lines)


def partial_audience_for(payload, lines):
    """Internal-only restrictions for a null Decision, always partly unknown.

    Shared parsing preserves known exclusions and every OR branch. These groups
    carry a private uncertainty marker and must never be serialized as Decision.
    """
    return _audience_for(payload, lines, partial=True)[0]


def _date_point(raw, payload, now):
    # Apply the same publication-based year inference and timezone handling as all deadlines.
    parsed = extract_deadline({'title': '学生报名截止' + raw, 'published_at': payload.get('published_at')}, now)
    return parsed['value'] if parsed['status'] == 'known' else None


def _state_at_end(value, now):
    if 'T' in value:
        return ('closed' if now >= datetime.fromisoformat(value) else 'open'), value
    return ('closed' if now.astimezone(BEIJING).date() > date.fromisoformat(value) else 'unknown'), None


def window_for(payload, lines, now):
    clauses = []
    for loc, text in lines:
        compact = re.sub(r'(?<=\d)\s+(?=[年月日时分])|(?<=[年月日时分])\s+(?=\d)', '', text)
        clauses.extend((loc, s) for s in re.split(r'[。；;！？!?\n，,]', compact)
                       if s.strip() and not _HISTORICAL.search(s) and not _DEPARTMENT_WINDOW.search(s))
    starts, ends, refs = set(), set(), []
    waiting = False
    open_evidence = []
    for loc, clause in clauses:
        ref = [loc] if loc else []
        if _CLOSED.search(clause):
            return 'closed', None, ref
        if _UNRESOLVED_END.search(clause):
            return 'unknown', None, ref
        interval = _WINDOW.search(clause)
        begin = _START.search(clause)
        if interval or begin:
            start = interval['start'] if interval else (begin['before'] or begin['after'])
            starts.add(_date_point(start, payload, now))
            if interval:
                if re.match(r'\s*[\d零一二三四五六七八九十半刻秒:：]', clause[interval.end():]):
                    return 'unknown', None, ref
                ends.add(_date_point(interval['end'], payload, now))
            refs.extend(ref)
        elif _NOT_STARTED.search(clause):
            waiting = True
        if _OPEN.search(clause):
            open_evidence.append(loc)

    deadline = extract_deadline({
        'published_at': payload.get('published_at'),
        'title': '\n'.join(s for _, s in clauses),
    }, now)
    if deadline['status'] == 'ambiguous':
        return 'unknown', None, []
    if deadline['status'] == 'known':
        ends.add(deadline['value'])
        refs.extend(loc for loc, s in clauses if loc and deadline['evidence'] in s)
    refs = list(dict.fromkeys(refs))
    if None in starts or None in ends or len(starts) > 1 or len(ends) > 1:
        return 'unknown', None, refs
    if starts:
        start = starts.pop()
        if 'T' in start:
            waiting |= now < datetime.fromisoformat(start)
        else:
            waiting |= now.astimezone(BEIJING).date() <= date.fromisoformat(start)
    if ends:
        state, closes = _state_at_end(ends.pop(), now)
        return ('unknown' if waiting and state == 'open' else state), closes, refs
    if open_evidence and not waiting and not any(re.search(r'截止|截至|至\s*\d|另行通知', s) for _, s in clauses):
        return 'open', None, list(dict.fromkeys(loc for loc in open_evidence if loc))
    return 'unknown', None, refs
