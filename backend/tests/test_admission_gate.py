"""模块三前两步：证据体检与学生准入。"""
from datetime import datetime

import pytest

from campus_backend.classification.admission import (
    assess_admission, assess_evidence, summarize,
)
from campus_backend.classification.service import analyze_document, personalize
from campus_backend.core.artifacts import make_artifact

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
