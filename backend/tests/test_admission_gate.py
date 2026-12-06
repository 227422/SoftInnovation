"""模块三前两步：证据体检与学生准入。"""
from datetime import datetime
import json
from pathlib import Path

import pytest

from campus_backend.classification.admission import (
    assess_admission, assess_evidence, summarize,
)
from campus_backend.classification.service import analyze_document, personalize
from campus_backend.classification.student_scope import student_evidence
from campus_backend.core.artifacts import make_artifact
from campus_backend.notice_decisions import decide

NOW = datetime.fromisoformat('2026-11-30T12:00:00+08:00')
PROFILE = {'school': '中南大学', 'college': '计算机学院', 'major': '计算机科学与技术', 'grade': 2}
STUDENT_BODY = ('计算机学院2026年程序设计竞赛开始报名，面向全院本科生，报名截止2026年12月5日17时，'
                '请同学在教务系统提交报名信息。')


def payload(title, content, body_status='complete', segments=()):
    return {'title': title, 'content': content, 'body_status': body_status, 'segments': list(segments)}


def document(title, content, body_status='complete', segments=()):
    return make_artifact('document', 'admission-notice', 'v1', {
        'title': title, 'content': content, 'body_status': body_status,
        'school': '中南大学', 'source_name': '学院通知',
        'source_url': 'https://example.csu.edu.cn/info/1.htm',
        'published_at': '2026-11-29', 'segments': list(segments) or [{'text': content, 'location': 'html:body'}],
    }, now=NOW)


def test_ordinary_student_notice_is_eligible():
    result = assess_admission(payload('程序设计竞赛报名通知', STUDENT_BODY))
    assert result['status'] == 'eligible'
    assert result['rules_version']


def test_complete_body_without_student_evidence_requires_review():
    body = ('本次项目接受报名，申请人应仔细阅读工作安排并按要求准备材料。'
            '请在规定时间内将申请表提交至办公室，工作人员将统一审核并公布结果，'
            '具体工作时间如有调整，将通过官方网站另行通知。')
    result = assess_admission(payload('项目申报工作通知', body))
    assert assess_evidence(payload('项目申报工作通知', body))['status'] == 'sufficient'
    assert result['status'] == 'review'
    assert result['evidence']


@pytest.mark.parametrize('title,body', [
    ('学生宿舍空调采购公告',
     '为改善学生住宿条件，学校拟采购空调设备，现向符合条件的供应商公开征集报价。'
     '请各投标单位按要求提交报价文件与企业资质，后勤部门负责组织评审，并按照采购程序公布成交结果。'),
    ('学院召开学生工作专题会议',
     '学院召开学生工作专题会议，党委书记、分管领导及各系负责人参加会议。'
     '会上总结学生培养经验，部署下一阶段重点工作，各部门将认真落实会议要求，持续提升管理服务水平。'),
    ('我校学生在创新大赛中取得佳绩',
     '近日，我校学生在创新大赛中取得佳绩，荣获一等奖。学校领导向获奖团队表示祝贺，'
     '参赛团队分享了备赛经验，充分展示了学校创新教育的成果。本次赛事已经圆满结束，报道由宣传部门发布。'),
    ('关于报送学生工作年度总结的通知',
     '各学院、各部门：请学生工作负责人汇总本单位年度工作情况，报送年度总结和人员考核材料。'
     '本次报送由各单位负责人审核签字后提交至办公室，办公室将统一汇总，用于内部工作考核与资料归档。'),
])
def test_student_mentions_do_not_admit_administration_or_news(title, body):
    result = assess_admission(payload(title, body))
    assert result['status'] == 'excluded'
    assert result['evidence']
    assert all(item['quote'] in {'title': title, 'content': body}[item['source']]
               for item in result['evidence'])


@pytest.mark.parametrize('limit', ['仅限', '只限', '限于'])
def test_student_safety_training_for_teachers_does_not_treat_its_topic_as_the_audience(limit):
    body = (f'本次学生实习安全培训{limit}教师参加。请各学院认真核对参加人员信息，'
            '由学院统一提交名单，培训结束后按照工作要求落实管理责任，后续工作安排另行通知。')
    assert assess_admission(payload('学生实习安全培训通知', body))['status'] == 'excluded'


@pytest.mark.parametrize('title,body', [
    ('师生共同出国交流活动报名通知',
     '欢迎全校学生和教师报名参加本次交流活动，请有意参加的同学在12月5日前提交申请。'
     '学院将组织报名资格审核并统一安排交流行程，参加人员应提前核对个人信息，具体行程安排另行公布。'),
    ('研究生学业奖学金评审通知',
     '面向全体在校研究生开展学业奖学金评审，请符合条件的研究生提交申请材料。'
     '学院将组织资格审核与评议，评审结果在官方网站公示，申请人如对评审结果有异议可在公示期间提出复核申请。'),
    ('国家励志奖学金拟推荐名单公示',
     '根据学校奖助学金评定办法，经个人申请、班级评议、学院审核，现将国家励志奖学金拟推荐名单予以公示。'
     '公示期为五个工作日，如对结果有异议，请在公示期内向学院办公室实名反映。'),
    ('关于修订学生宿舍管理规定的通知',
     '本规定适用于全体在校学生，学生应按规定办理入住手续并遵守宿舍安全要求。'
     '住宿期间如需调整床位，请按规定提交申请，由学院审核后办理，违反住宿管理要求的按照有关制度处理。'),
])
def test_student_and_joint_matters_require_and_return_positive_evidence(title, body):
    result = assess_admission(payload(title, body))
    assert result['status'] == 'eligible'
    assert result['evidence']
    assert all(item['quote'] in {'title': title, 'content': body}[item['source']]
               for item in result['evidence'])


def test_bare_student_mention_without_a_student_matter_requires_review():
    body = ('本项目介绍了近年来学校的建设情况，资料中涉及学生、教师及合作单位等多方面内容。'
            '具体项目内容、时间安排和相关背景已经汇总在本页，后续安排尚未确定，'
            '现将有关说明发布供查阅，详细信息请关注官方网站。')
    assert assess_admission(payload('项目情况介绍', body))['status'] == 'review'


@pytest.mark.parametrize('statement', [
    '学生不得报名此次活动。',
    '学校不面向学生报名。',
    '不允许学生报名此次活动。',
    '本次活动禁止学生申请。',
    '请学生不要申请此次活动。',
    '本次活动不适用于在校研究生。',
    '请同学不要充值。',
    '本次招聘对象不包含应届毕业生。',
])
def test_negated_student_participation_is_not_positive_evidence(statement):
    body = statement + ('本次活动的时间安排与材料要求以官方通知为准。相关信息已经公布，'
                        '如对办理流程或审核结果有疑问，请联系办公室，后续安排如有调整将另行通知。')
    notice = payload('活动安排说明', body)
    assert assess_evidence(notice)['status'] == 'sufficient'
    assert assess_admission(notice)['status'] == 'review'
    assert student_evidence(notice) == []


@pytest.mark.parametrize('separator', ['。', '，', '；', '，但', '但'])
@pytest.mark.parametrize('invitation', ['欢迎学生报名参加公开交流会。', '学生可以报名公开交流会。'])
def test_local_student_exclusion_does_not_hide_a_separate_opportunity(separator, invitation):
    body = ('学生不得报名内部培训' + separator + invitation +
            '学院将组织活动资格审核并统一安排交流行程，参加人员应提前核对个人信息。'
            '具体时间和地点已经公布，后续安排如有调整将通过官方网站另行通知。')
    notice = payload('教职工培训及公开交流活动安排', body)
    result = assess_admission(notice)
    assert result['status'] == 'eligible'
    assert any('欢迎学生' in item['quote'] or '学生可以' in item['quote'] for item in result['evidence'])
    assert all('不得' not in item['quote'] for item in result['evidence'])


@pytest.mark.parametrize('audience', [
    '仅限研究生参加。',
    '活动对象为全校在校学生。',
    '参赛对象为全日制研究生。',
])
def test_explicit_student_audience_does_not_require_an_invitation_verb(audience):
    body = audience + ('本次活动的时间安排与材料要求以官方通知为准。相关信息已经公布，'
                       '如对办理流程或审核结果有疑问，请联系办公室，后续安排如有调整将另行通知。')
    result = assess_admission(payload('暑期夏令营通知', body))
    assert result['status'] == 'eligible'
    assert any(item['quote'] in audience for item in result['evidence'])


def test_student_administration_department_is_not_a_student_audience():
    body = ('活动对象为研究生院工作人员。请按要求提交年度管理材料。'
            '本次活动的时间安排与材料要求以官方通知为准。相关信息已经公布，'
            '如对办理流程或审核结果有疑问，请联系办公室，后续安排如有调整将另行通知。')
    assert assess_admission(payload('材料更新工作安排', body))['status'] == 'review'


@pytest.mark.parametrize('title,body', [
    ('教职工年度考核工作通知',
     '本次年度考核仅限在职教职工，请各部门按要求组织填报材料并开展年度考核。'
     '各单位负责人审核汇总后统一提交人事办公室，逾期不再受理，人事部门将按规定完成审核与归档工作。'),
    ('学生工作干部培训通知',
     '本次培训面向学生工作干部和辅导员，参训人员为各学院分管领导及学生管理工作人员。'
     '请各单位统一汇总参加人员名单并报送至办公室，培训结束后将集中开展工作交流并部署年度考核任务。'),
    ('内部系统材料更新通知',
     '办理对象仅限在职教职工，学生无需提交材料。请按要求更新个人岗位信息。'
     '各单位负责人审核汇总后统一提交人事办公室，逾期不再受理，人事部门将按规定完成审核与归档工作。'),
    ('学院举办大学生创新竞赛',
     '近日，学院举办大学生创新竞赛。来自各专业的学生参加了比赛，比赛现场气氛热烈。'
     '活动已经圆满结束，参赛队伍展示了研究成果，充分展现了学院创新人才培养成效。本次报道由学院宣传部门发布。'),
])
def test_explicit_staff_only_scope_and_past_news_are_excluded(title, body):
    result = assess_admission(payload(title, body))
    assert result['status'] == 'excluded'
    assert all(item['quote'] in {'title': title, 'content': body}[item['source']]
               for item in result['evidence'])


def test_news_with_a_real_followup_student_invitation_is_not_pure_news():
    body = ('近日我校团队在创新大赛中取得佳绩，现举办经验分享活动。欢迎全校学生报名参加分享会，'
            '请有意参加的同学在12月5日前提交报名信息。学院将统一安排活动场地，'
            '参加人员应提前核对个人信息，具体时间安排另行公布。')
    assert assess_admission(payload('我校团队取得佳绩暨经验分享会报名通知', body))['status'] == 'eligible'


@pytest.mark.parametrize('line_number,expected', [
    (1974, 'eligible'), (1554, 'eligible'), (1541, 'eligible'),
    (76, 'eligible'), (1422, 'eligible'), (943, 'eligible'), (1790, 'excluded'),
])
def test_original_notice_admission_matches_its_audience(line_number, expected):
    corpus = (Path(__file__).resolve().parents[2]
              / 'docs/quality/corpus/module3-student/labeled-notices-3354.jsonl')
    with corpus.open(encoding='utf-8') as source:
        row = next(json.loads(line) for number, line in enumerate(source, 1)
                   if number == line_number)
    notice = payload(row['title'], row['body'])
    result = assess_admission(notice)
    assert result['status'] == expected, (row['title'], result)
    assert decide(document(row['title'], row['body']), now=NOW, backend='rules')['admission'] == expected
    assert all(item['quote'] in notice[item['source']] for item in result['evidence'])


@pytest.mark.parametrize('project', ['教学改革项目', '教学改革研究项目', '教改项目'])
def test_teacher_reform_projects_are_not_student_competition_opportunities(project):
    title = f'关于本年度{project}申报的通知'
    body = (f'全校在职在岗教师均可申报{project}。在大学生创新大赛中获奖的指导教师可获得项目奖励。'
            '各单位审核申请材料后统一报送，项目立项结果将在官方网站公示，具体工作要求以通知为准。')
    result = assess_admission(payload(title, body))
    assert result['status'] == 'excluded'
    assert all(item['quote'] in {'title': title, 'content': body}[item['source']]
               for item in result['evidence'])


@pytest.mark.parametrize('invitation', ['欢迎有意参与的同学报名参加。', '招募对象为全校本科生。'])
def test_reform_project_with_a_real_student_recruitment_remains_eligible(invitation):
    body = ('本教学改革项目由在岗教师申报，现招募研究助理。' + invitation +
            '请按公布的安排准备材料并核对个人信息，学院将统一审核，后续安排另行通知。')
    assert assess_admission(payload('教学改革项目学生助理招募通知', body))['status'] == 'eligible'


@pytest.mark.parametrize('verb', ['请', '欢迎'])
@pytest.mark.parametrize('instruction', ['各学院统计', '各单位核对', '各部门核对', '统计', '汇总', '报送'])
def test_internal_student_statistics_cannot_bypass_administrative_exclusion(verb, instruction):
    title = '关于报送年度工作总结的通知'
    body = (f'{verb}{instruction}学生转专业人数，汇总本年度教学管理工作情况。'
            '报送材料由各单位负责人审核签字后统一提交至教务处，用于内部工作考核与资料归档，'
            '学生无需提交任何材料。')
    assert assess_admission(payload(title, body))['status'] == 'excluded'
    assert decide(document(title, body), now=NOW, backend='rules')['admission'] == 'excluded'


@pytest.mark.parametrize('separator', [' ', '\n'])
def test_original_competition_deadline_spacing_does_not_make_it_news(separator):
    corpus = (Path(__file__).resolve().parents[2]
              / 'docs/quality/corpus/module3-student/labeled-notices-3354.jsonl')
    with corpus.open(encoding='utf-8') as source:
        row = next(json.loads(line) for number, line in enumerate(source, 1) if number == 1974)
    assert '2026年10月25日前' in row['body']
    body = row['body'].replace('2026年10月25日前', f'2026年10月25{separator}日前')
    assert assess_admission(payload(row['title'], body))['status'] == 'eligible'
    assert decide(document(row['title'], body), now=NOW, backend='rules')['admission'] == 'eligible'


@pytest.mark.parametrize('title,statement', [
    ('大学生市场调查大赛报名通知', '本赛事已成功举办16届。近日发布本届安排，参赛对象为全校本科生。'),
    ('优秀毕业生评选通知', '申请条件包括曾荣获校级荣誉，材料在12月31日前提交。'),
    ('学生评选申请通知', '近日启动本届评选，申请条件包括曾荣获校级荣誉。'),
])
def test_active_student_notices_are_not_news_because_of_background_achievements(title, statement):
    body = statement + ('申请人应按公布的时间安排准备材料，认真核对个人信息，'
                        '学院将统一审核并公布结果，后续如有调整将通过官方网站另行通知。')
    assert assess_admission(payload(title, body))['status'] == 'eligible'


def test_explicit_body_student_application_takes_priority_over_background_award_news():
    body = ('近日启动本届评选，申请条件包括曾荣获校级荣誉。符合条件的学生可以提交申请，'
            '申请人应按公布的时间安排准备材料，认真核对个人信息，学院将统一审核并公布结果，'
            '后续如有调整将通过官方网站另行通知。')
    assert assess_admission(payload('本届评选工作安排', body))['status'] == 'eligible'


@pytest.mark.parametrize('title,body', [
    ('市场调查大赛报名通知',
     '本赛事已成功举办16届。近日发布本届报名安排，参赛对象为全校本科生。'
     '报名材料由学院统一审核，具体时间要求和作品格式以官方网站说明为准，后续安排另行通知。'),
    ('关于本年度评选工作的通知',
     '本次评选面向全校本科生。近日启动申请，申请条件包括曾荣获校级荣誉。'
     '申请材料由学院统一审核，相关结果将在官网公示，后续安排另行通知。'),
])
def test_current_notice_can_identify_its_student_audience_in_the_body(title, body):
    assert assess_admission(payload(title, body))['status'] == 'eligible'


@pytest.mark.parametrize('title,audience', [
    ('市场调查大赛报名通知', '本次不面向全校本科生。'),
    ('市场调查大赛报名活动回顾', '本次参赛对象为全校本科生。'),
])
def test_news_or_negated_body_audience_does_not_become_a_current_student_notice(title, audience):
    body = ('本赛事已成功举办16届。近日发布本届活动报道，' + audience
            + '参赛团队分享了备赛经验，充分展示了学校创新教育的成果。'
            '本次赛事已经圆满结束，报道由宣传部门发布。')
    assert assess_admission(payload(title, body))['status'] == 'excluded'


@pytest.mark.parametrize('matter', ['补写卡', '充值', '补退选', '退选', '缓考', '补考', '体测', '转专业'])
def test_student_daily_service_requests_are_positive_evidence(matter):
    body = (f'请同学根据需要完成{matter}，认真核对个人信息。'
            '相关办理要求和时间安排已经公布，由学院统一核对材料并给出答复，'
            '具体安排以官方网站后续通知为准。')
    assert assess_admission(payload('本学期办理安排', body))['status'] == 'eligible'


@pytest.mark.parametrize('label', ['招募对象', '招聘对象'])
def test_graduate_recruitment_audience_is_positive_evidence(label):
    body = (f'{label}：2027届应届毕业生。'
            '应聘人员应通过网上入口投递简历，公司将统一安排笔试和面试，'
            '录用后提供岗前培训和职业发展支持，具体时间安排以官方网站后续通知为准。')
    assert assess_admission(payload('春季校园招聘', body))['status'] == 'eligible'


@pytest.mark.parametrize('body_status', ['title_only', 'unavailable', 'restricted', 'login_required'])
def test_unread_student_body_cannot_supply_admission_evidence(body_status):
    result = assess_admission(payload('程序设计竞赛报名通知', STUDENT_BODY, body_status))
    assert result['status'] == 'review'


@pytest.mark.parametrize('title,subject', [
    ('优秀团干、优秀团员评选名单公示', '经个人申报、学院评议，现将名单公示如下：\n本科生：一人\n研究生：一人'),
    ('学生会、研究生会五四评优拟推荐名单公示', '经个人申请、学院评议，现将拟推荐名单公示如下，名单按各组织分别列示。'),
    ('团员发展对象名单公示', '经本人申请、团支部推荐、学院考察，拟将以下7名同学列为团员发展对象，现将名单公示。'),
    ('入党积极分子名单公示', '经本人申请、团支部推荐、学院考察，拟将以下92名同学列为入党积极分子，现将名单公示。'),
    ('大学生体育文化节评优推荐名单公示', '经本人申请和学院评审会讨论，现将个人和班级拟推荐名单公示。'),
    ('优秀毕业生评选名单公示', '经过班级推荐、民主评议和学院评选，现将拟推荐名单予以公示。'),
    ('团支部“百强”主题团日活动创新大赛初评结果公示', '根据学校有关要求，经参赛材料审核与学院评议，拟推荐汉语言文学2303团支部参与校级评审，现将拟推荐名单予以公示。'),
    ('博士开放日报名通知', '面向对象：\n2027年12月31日前毕业的应届博士研究生。\n活动时间：12月20日，欢迎参加企业参访。'),
])
def test_student_results_and_multiline_audience_are_positive_evidence(title, subject):
    body = subject + '公示期或报名期内如有疑问，请向学院办公室反馈，学院将统一核对材料并给出答复，具体安排以官方网站后续通知为准。'
    result = assess_admission(payload(title, body))
    assert result['status'] == 'eligible'
    assert all(item['quote'] in {'title': title, 'content': body}[item['source']]
               for item in result['evidence'])


@pytest.mark.parametrize('title,content,body_status', [
    ('湖南省创业投资基金项目申报通知', '', 'title_only'),
    ('《普通物理》考试大纲', '《普通物理》考试大纲', 'complete'),
    ('中南大学物理学院2026年拔尖创新计划选拔工作通知',
     '中南大学物理学院\n中南大学物理学院2026年拔尖创新计划选拔工作通知', 'complete'),
])
def test_missing_body_goes_to_review_instead_of_being_classified(title, content, body_status):
    evidence = assess_evidence(payload(title, content, body_status))
    assert evidence['status'] == 'insufficient'
    assert evidence['gaps'][0]['code'] == 'no_body'
    assert assess_admission(payload(title, content, body_status))['status'] == 'review'


def test_damaged_page_with_only_a_generic_title_is_review_not_a_guess():
    result = assess_admission(payload('通知', '', 'title_only'))
    assert result['status'] == 'review'
    assert {'no_body', 'placeholder_title'} <= {gap['code'] for gap in assess_evidence(
        payload('通知', '', 'title_only'))['gaps']}


def test_generic_title_still_usable_when_body_is_complete():
    # 采集把 <title> 取成栏目名时，正文完整仍可判定；标题缺陷另属采集侧问题。
    body = STUDENT_BODY + ('参赛作品须为原创，提交时请附设计说明与运行截图。学院将组织初评与现场答辩，'
                           '按评审结果推荐参加校级比赛。各组别分设一二三等奖，获奖队伍可按学院规定'
                           '申请创新学分。报名表请在学院网站下载，填写后交至教务办公室，'
                           '逾期不再受理。比赛安排如有调整，将通过学院公众号另行通知，'
                           '请报名同学留意查看。联系人：教务办张老师，电话88830001。')
    result = assess_admission(payload('通知公告', body))
    assert result['status'] == 'eligible'


def test_missing_name_list_in_attachment_does_not_block_a_clear_notice():
    # 公示事项本身在正文说清了，附件只是名单，不应整条送审。
    body = ('根据学校奖助学金评定办法，经个人申请、班级评议、学院审核，现将2026年国家励志奖学金'
            '拟推荐名单予以公示，公示期为2026年11月20日至11月24日。如对结果有异议，'
            '请在公示期内向学院学生工作办公室反映。具体名单见附件。')
    result = assess_admission(payload('国家励志奖学金拟推荐名单公示', body, 'partial'))
    assert result['status'] == 'eligible'
    assert assess_evidence(payload('国家励志奖学金拟推荐名单公示', body, 'partial'))['gaps'] == []


def test_thin_body_that_points_everything_to_attachment_is_review():
    body = '本次评审的具体要求、材料清单与评分标准详见附件。'
    evidence = assess_evidence(payload('2026年研究生学业奖学金评审通知', body, 'partial'))
    assert 'attachment_unread' in {gap['code'] for gap in evidence['gaps']}
    assert assess_admission(payload('2026年研究生学业奖学金评审通知', body, 'partial'))['status'] == 'review'


@pytest.mark.parametrize('title,content', [
    ('中南大学职工出国相关表格', '出国离岗人员工作交接情况表。'),
    ('冶金与环境学院2026年专业技术职务评审办法',
     '经学院党政联席会讨论通过，制订本办法。学院成立职称评审工作领导小组，负责本单位申报职称教职工的资格审查。'),
    ('中南大学校医院2026年下半年教职工集中体检通知',
     '为满足部分教职工集中体检的习惯和需求，校医院将组织2026年下半年教职工集中体检。'),
])
def test_staff_only_matters_are_excluded_even_with_thin_or_missing_body(title, content):
    result = assess_admission(payload(title, content, 'title_only' if not content else 'complete'))
    assert result['status'] == 'excluded'
    assert result['evidence']
    assert all(item['quote'] for item in result['evidence'])


@pytest.mark.parametrize('title,content', [
    ('师生共同出国交流活动报名通知', '面向全校学生和教师，学生报名截止2026年11月20日。'),
    ('面向2027届毕业生的中学教师岗位招聘', '应届毕业生可以申请，提供教师岗位。'),
])
def test_student_or_graduate_opportunities_are_not_excluded(title, content):
    assert assess_admission(payload(title, content))['status'] != 'excluded'


def test_analysis_payload_carries_both_steps_and_suppresses_push_for_review():
    shared = analyze_document(document('《量子力学》考试大纲', '《量子力学》考试大纲'), now=NOW)
    check, admission = shared['payload']['evidence_check'], shared['payload']['admission']
    assert check['status'] == 'insufficient' and admission['status'] == 'review'
    result = personalize(document('《量子力学》考试大纲', '《量子力学》考试大纲'), PROFILE, now=NOW, analysis=shared)
    assert result['admission']['status'] == 'review'
    assert result['routing']['notify_eligible'] is False


def test_eligible_analysis_keeps_existing_push_flag():
    doc = document('程序设计竞赛报名通知', STUDENT_BODY)
    shared = analyze_document(doc, now=NOW)
    assert shared['payload']['admission']['status'] == 'eligible'
    result = personalize(doc, PROFILE, now=NOW, analysis=shared)
    assert result['admission']['status'] == 'eligible'


def test_summary_counts_states_and_gaps():
    cases = [payload('竞赛报名通知', STUDENT_BODY),
             payload('某事项通知', '', 'title_only'),
             payload('教职工出访手续办理通知', '本次办理仅限在职教职工。')]
    rows = []
    for case in cases:
        evidence = assess_evidence(case)
        rows.append(dict(assess_admission(case, evidence=evidence), gaps=evidence['gaps']))
    report = summarize(rows)
    assert report['status'] == {'eligible': 1, 'review': 1, 'excluded': 1}
    assert report['gaps'] == {'no_body': 1}


@pytest.mark.parametrize('title,subject,category', [
    ('关于举办中南大学大学生软件创新大赛的通知', '学生可组队参赛。', 'competition'),
    ('正大杯报名', '学生请按组委会要求报名。', 'competition'),
    ('辩论赛报名', '面向在校本科生选拔辩手。', 'competition'),
    ('推荐免试攻读硕士研究生申请安排', '申请材料含竞赛获奖证明。', 'further_study'),
    ('学生交换项目遴选', '现接受学生申请交流名额。', 'further_study'),
    ('毕业生校园招聘双选会', '请有意应聘的毕业生到场。', 'employment'),
    ('通知公告', '本次校园招聘面向应届毕业生，请投递简历。', 'employment'),
    ('实验室科研项目招募', '参加项目有助于升学或就业。', 'daily'),
    ('奖学金评定公示', '竞赛获奖证书作为申请材料。', 'daily'),
    ('调课通知', '请学生按新课表上课。', 'daily'),
    ('数学建模竞赛志愿者招募', '请愿意提供赛务服务的学生报名。', 'daily'),
])
def test_admitted_document_publishes_one_student_category(title, subject, category):
    content = subject + '请相关同学查阅本通知并核对个人信息，如对时间或要求有疑问，请在本周五下午五点前联系学院办公室。学院将通过官方网站公布后续安排。'
    verdict = analyze_document(document(title, content), now=NOW)['payload']['verdict']
    assert verdict['admission'] == 'eligible'
    assert verdict['category'] == category
    assert verdict['components']['category']
    if title.startswith('关于举办中南'):
        assert verdict['contest_id'] == 'A08'
        assert verdict['competition_matches'] == ['benefit', 'professional', 'broad']
    if title == '辩论赛报名':
        assert verdict['contest_policy'] == 'unverified'
        assert verdict['competition_matches'] == []
