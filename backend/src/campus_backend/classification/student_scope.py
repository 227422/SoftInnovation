"""Evidence-based student scope, independent of categories and personal profiles.

Student mentions alone prove neither eligibility nor an exception to a clear
administrative or news exclusion. Positive admission needs audience or matter evidence.
"""
import re

VERSION = '1.3'
_STUDENT = (r'(?:(?:本科生|研究生|硕士生|博士生|毕业生|大学生)(?!院|处|办|工作|管理)'
            r'|同学|师生|学生(?!工作|管理|事务|处|办公室))')
_STUDENT_SUBJECT = rf'{_STUDENT}(?:代表)?[ \t]*'
_DAILY_SERVICE = r'(?:补?写卡|充值|补退选|退选|缓考|补考|体测|转专业)'
_ACTION = rf'(?:报名|申请|参加|提交|填报|办理|领取|参赛|应聘|投递|选课|{_DAILY_SERVICE})'
# A direct invitation/request establishes participation; merely mentioning the
# beneficiaries of procurement or a student-affairs office does not.
_STUDENT_ACTION = re.compile(
    r'(?:欢迎|请)(?:(?!各学院|各单位|各部门|统计|汇总|报送)[^。；;！？!?\n，,]){0,15}'
    rf'{_STUDENT}[^。；;！？!?\n，,]{{0,20}}{_ACTION}'
    rf'|{_STUDENT}[^。；;！？!?\n，,]{{0,12}}(?:均可|可以|可|须|应|需|请|务必)[^。；;！？!?\n，,]{{0,12}}{_ACTION}'
    rf'|{_STUDENT_SUBJECT}(?:仅限|只限|限于)[^。；;！？!?\n，,]{{0,12}}{_ACTION}'
    rf'|{_STUDENT}(?:报名|申请)截止')
_NEGATED_ACTION = re.compile(
    r'无需|无须|不得|不能|不可|不需|不必|不再|不要|不包含|不包括|禁止|严禁|请勿|未开放'
    r'|(?:不|未)(?:予以)?(?:面向|适用|允许|接受|开放|准许)')
_CLAUSE_BOUNDARY = re.compile(r'[。；;！？!?\n，,]|但是|然而|不过|但|而')
_STUDENT_AUDIENCE = re.compile(
    rf'(?:面向(?:对象)?|适用于|仅限|只限|限于|(?:申请|报名|参加|活动|参赛|参与|适用|招募|招聘)对象)[：:为是]?\s*'
    rf'[^。；;！？!?\n，,]{{0,25}}{_STUDENT}'
    rf'|请[^。；;！？!?\n，,]{{0,12}}{_STUDENT}[^。；;！？!?\n，,]{{0,18}}(?:查阅|核对|上课|咨询|遵守|留意)')
_STUDENT_MATTER = re.compile(
    r'奖助学金|奖学金|助学金|助学贷款|勤工助学|推荐免试|推免|保研|研究生招生|研究生入学考试'
    r'|教师资格(?:考试|证考试)|学生(?:宿舍|实习)(?:管理|安全|纪律|规定)'
    rf'|{_STUDENT}[^。；;！？!?\n，,]{{0,18}}(?:竞赛|大赛|报名|申请|选拔|招募|招聘|选课|考试|交流|交换|评选|评优|公示|名单|{_DAILY_SERVICE})')
_PUBLICATION = re.compile(r'公示|名单|评优|评选结果')
_STUDENT_RESULT = re.compile(
    r'(?:本科生|研究生)[：:]|\d+名(?:同学|学生)(?:列为|拟推荐)|班级推荐|\d{4}(?:班|团支部)')
_STAFF_TRAVEL = re.compile(r'(?:教职工|职工|教师)[^。；\n]{0,12}(?:出国|出境|出访)[^。；\n]{0,12}(?:表格|手续|审批|交接|管理办法)')
_CLASSROOM_ENTRY = re.compile(r'课堂教学准入')
_TEACHER_APPLICATION = re.compile(r'教师\s*申请(?:授课|新上[^。；\n]{0,10}课程)|已获得[^。；\n]{0,15}教师资格证的教师')
_SYLLABUS_TEMPLATE = re.compile(r'教学大纲(?:格式|模板)')
# 下列事项主体是教职工本人或单位内部流转，学生既不能参加也无从办理。
_TECHNICAL_TITLE = re.compile(r'(?:专业技术职务|职称)(?:评审|评定|评聘|申报)')
_STAFF_CHECKUP = re.compile(r'(?:教职工|在职职工|离退休职工)[^。；\n]{0,10}(?:集中)?体检')
_STAFF_HIRING = re.compile(r'(?:公派|外派|海外)[^。；\n]{0,12}教师(?:岗位)?(?:招聘|遴选|选派)')
_STAFF_MATTER = re.compile(r'(?:教职工|职工|教师|辅导员|学生工作干部)[^。；\n]{0,12}(?:培训|考核|绩效|薪酬|考勤|岗位聘任)')
_TEACHING_REFORM = re.compile(r'教学改革(?:研究)?项目|教改项目')
_TEACHER_PROJECT_APPLICANT = re.compile(
    r'(?:教师|教职工|教学管理工作者)\s*(?:均可|可以|可|须|应|需)?\s*(?:申报|申请)'
    r'|(?:申报|申请)对象[：:为是]?\s*[^。；;！？!?\n，,]{0,12}(?:教师|教职工|教学管理工作者)')
_STAFF_ONLY = re.compile(r'(?:仅限|只限|限于)[^。；;！？!?\n，,]{0,10}(?:教职工|职工|教师(?!技能|资格|教育)|辅导员)[^。；;！？!?\n，,]*')
_PROCUREMENT = re.compile(r'(?:招标|采购|询价|竞争性磋商|中标|成交)(?:公告|公示|结果|项目|公告栏)?')
_ADMIN_MEETING = re.compile(r'(?:党政联席|党委|行政办公|工作|管理|专题)[^。；\n]{0,10}(?:会议|座谈会)')
_ADMIN_REPORT = re.compile(r'(?:报送|提交|填报)[^。；\n]{0,20}(?:工作总结|年度总结|工作计划|人员考核|经费预算)')
_NEWS = re.compile(r'成功(?:举办|举行|召开)|圆满(?:结束|落幕)|取得佳绩|喜获|荣获|(?:活动|会议|赛事)(?:纪实|回顾|报道)')


def _text(notice):
    title = str(notice.get('title') or '')
    content = str(notice.get('content') or '')
    if str(notice.get('body_status') or '').lower() in ('title_only', 'unavailable', 'restricted', 'login_required'):
        content = ''
    return title, content


def student_evidence(notice):
    """Quote positive student audience/matter evidence, without deciding admission."""
    evidence = []
    title, content = _text(notice)
    for source, text in (('title', title), ('content', content)):
        match = (_student_action(text) or _positive_match(_STUDENT_AUDIENCE, text)
                 or _positive_match(_STUDENT_MATTER, text))
        if match:
            evidence.append({'source': source, 'quote': match.group(0)})
    # Name lists often identify their student recipients in section headings
    # or nomination statements rather than asking them to apply again.
    publication, recipients = _PUBLICATION.search(title), _STUDENT_RESULT.search(content)
    if not evidence and publication and recipients:
        evidence = [{'source': 'title', 'quote': publication.group(0)},
                    {'source': 'content', 'quote': recipients.group(0)}]
    return evidence


def _student_action(text):
    return _positive_match(_STUDENT_ACTION, text)


def _positive_match(pattern, text):
    """Ignore locally negated evidence while continuing to other opportunities."""
    start = 0
    while match := pattern.search(text, start):
        # The pattern may start after "不" (e.g. at "面向学生"), so include its
        # local prefix. A comma, sentence end or contrast starts a new claim.
        prefix = _CLAUSE_BOUNDARY.split(text[:match.start()])[-1]
        if not _NEGATED_ACTION.search(prefix + match.group(0)):
            return match
        # Retry overlapping matches: a negated first student phrase can otherwise
        # consume "但学生可以报名" and hide that second, genuine invitation.
        start = match.start() + 1
    return None


def assess_student_scope(notice):
    """Return exclusion evidence, or no exclusion; never infer positive eligibility."""
    title, content = _text(notice)
    result = {'rules_version': VERSION, 'status': 'not_excluded',
              'reason': '未命中明确行政、教工或纯新闻事项；仍需核对学生准入证据', 'evidence': []}
    # Actual student participation can coexist with staff work. A student word,
    # audience label or a scholarship mentioned in administrative news cannot.
    if _student_action(content):
        return result
    travel = _STAFF_TRAVEL.search(title)
    entry, teacher = _CLASSROOM_ENTRY.search(title), _TEACHER_APPLICATION.search(content)
    template = _SYLLABUS_TEMPLATE.search(title)
    technical = _TECHNICAL_TITLE.search(title)
    checkup = _STAFF_CHECKUP.search(title)
    hiring = _STAFF_HIRING.search(title)
    staff_matter = _STAFF_MATTER.search(title)
    reform = _TEACHING_REFORM.search(title) if re.search(r'申报|申请', title) else None
    reform_applicant = _positive_match(_TEACHER_PROJECT_APPLICANT, content)
    # 仅接受紧邻“仅限”的学生主语，不能把“学生实习安全培训”当作学生本人。
    staff_only = next((match for match in _STAFF_ONLY.finditer(content)
                       if not (re.search(rf'{_STUDENT_SUBJECT}\Z', content[:match.start()])
                               or re.search(_STUDENT, match.group(0)))), None)
    procurement = _PROCUREMENT.search(title)
    meeting = _ADMIN_MEETING.search(title)
    report = _ADMIN_REPORT.search(title)
    news = _NEWS.search(title)
    news_body = _NEWS.search(content)
    # 当前学生报名、申请、评选通知中的历届成绩或获奖资格，不是纯新闻。
    student_notice = ((_positive_match(_STUDENT_MATTER, title)
                       or _positive_match(_STUDENT_AUDIENCE, content))
                      and re.search(r'(?:报名|申请|评选).*(?:通知|安排|办法|指南)', title))
    if travel:
        reason = '明确为职工出国/出访手续或工作交接材料'
        evidence = [{'source': 'title', 'quote': travel.group(0)}]
    elif entry and teacher:
        reason = '明确为教师申请授课的课堂教学准入流程'
        evidence = [{'source': 'title', 'quote': entry.group(0)},
                    {'source': 'content', 'quote': teacher.group(0)}]
    elif template and all(word in content for word in ('大纲制订', '大纲审核', '大纲批准')):
        reason = '教学大纲编制审核模板，属于教学管理工作材料'
        evidence = [{'source': 'title', 'quote': template.group(0)}] + [
            {'source': 'content', 'quote': word} for word in ('大纲制订', '大纲审核', '大纲批准')]
    elif technical:
        reason = '专业技术职务（职称）评审办法，办理主体为申报职称的教职工'
        evidence = [{'source': 'title', 'quote': technical.group(0)}]
    elif checkup:
        reason = '教职工集中体检安排，学生不参加'
        evidence = [{'source': 'title', 'quote': checkup.group(0)}]
    elif hiring:
        reason = '公派汉语教师选派与招聘，属于教职工岗位事项'
        evidence = [{'source': 'title', 'quote': hiring.group(0)}]
    elif staff_matter:
        reason = '教职工培训、考核或岗位管理事项'
        evidence = [{'source': 'title', 'quote': staff_matter.group(0)}]
    elif reform and reform_applicant:
        reason = '教学改革项目由教师或教学管理人员申报，属于教工事项'
        evidence = [{'source': 'title', 'quote': reform.group(0)},
                    {'source': 'content', 'quote': reform_applicant.group(0)}]
    elif staff_only:
        reason = '原文明确限定办理对象为教职工'
        evidence = [{'source': 'content', 'quote': staff_only.group(0)}]
    elif procurement:
        reason = '采购或招标公告，属于单位内部事务'
        evidence = [{'source': 'title', 'quote': procurement.group(0)}]
    elif meeting:
        reason = '行政或工作会议信息，未发现学生可参与的事项'
        evidence = [{'source': 'title', 'quote': meeting.group(0)}]
    elif report:
        reason = '单位工作材料报送，属于内部管理事务'
        evidence = [{'source': 'title', 'quote': report.group(0)}]
    elif news:
        reason = '活动成果或新闻报道，未发现学生可参与的事项'
        evidence = [{'source': 'title', 'quote': news.group(0)}]
    elif news_body and not student_notice and re.search(r'报道|近日', content):
        reason = '正文为已发生的活动成果报道，未发现学生可参与的事项'
        evidence = [{'source': 'content', 'quote': news_body.group(0)}]
    else:
        return result
    return {'rules_version': VERSION, 'status': 'excluded', 'reason': reason, 'evidence': evidence}


def apply_student_scope(notice, result):
    """Apply this shared content gate to one freshly computed rule result."""
    scope = assess_student_scope(notice)
    result['student_scope'] = scope
    if scope['status'] == 'excluded':
        result['routing'] = {'status': 'excluded', 'reason': scope['reason'],
                             'notify_eligible': False, 'change_alert': False}
        result['relevance']['status'] = 'irrelevant'
        result['relevance']['reasons'].append(scope['reason'])
    return scope
