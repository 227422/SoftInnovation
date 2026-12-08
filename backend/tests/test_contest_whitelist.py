"""Competition visibility uses college event names independently of strict recognition."""
import pytest

from campus_backend.notice_decisions import contests


CATALOG_TITLES = [
    ('A02', '国际大学生程序设计竞赛报名'),
    ('A06', '蓝桥杯大赛报名'),
    ('A08', '中南大学大学生软件创新大赛报名'),
    ('A09', '全国大学生软件创新大赛报名'),
    ('A11', '全国大学生信息安全竞赛报名'),
    ('A12', '全国大学生信息安全竞赛报名'),
    ('A13', '华为ICT大赛报名'),
    ('AS01', '中国软件杯大学生软件设计大赛报名'),
    ('AS05', '中国高校计算机大赛报名'),
    ('C05', '中国国际大学生创新大赛报名'),
    ('C06', '挑战杯全国大学生课外学术科技作品竞赛报名'),
    ('C07', '挑战杯中国大学生创业计划竞赛报名'),
    ('C10', '中国大学生服务外包创新创业大赛报名'),
    ('C14', '中国机器人大赛暨RoboCup机器人世界杯中国赛报名'),
    ('C15', '全国大学生智能汽车竞赛报名'),
    ('N03', '全国大学生嵌入式芯片与系统设计竞赛报名'),
    ('N07', '中国机器人及人工智能大赛报名'),
    ('B01', '全国大学生英语竞赛报名'),
    ('B04', '全国大学生数学竞赛报名'),
    ('C08', '全国大学生电子商务创新、创意及创业挑战赛报名'),
    ('C11', '中国大学生服务外包创新创业大赛报名'),
    ('C12', '全国高校商业精英挑战赛报名'),
    ('C01', '全国大学生数学建模竞赛报名'),
    ('C03', '全国大学生统计建模大赛报名'),
    ('C04', '全国大学生市场调查与分析大赛报名'),
]


def whitelist(title='', content='', *, catalog=None, **fields):
    return contests.match_contest_whitelist(
        {'title': title, 'content': content, **fields},
        contests.CONTESTS if catalog is None else catalog,
    )


@pytest.mark.parametrize('contest_id,title', CATALOG_TITLES)
def test_each_catalog_event_matches_without_track_or_policy(contest_id, title):
    assert whitelist(title, catalog={contest_id: contests.CONTESTS[contest_id]}) is True


@pytest.mark.parametrize('title', [
    '全国大学生数学竞赛广东赛区数学专业组决赛',
    '全国大学生英语竞赛A类报名',
    '华为ICT大赛创新赛报名',
    '蓝桥杯艺术设计赛报名',
    '全国大学生软件创新大赛校内选拔赛报名',
    '全国大学生信息安全竞赛暂停报名通知',
])
def test_visibility_does_not_apply_strict_tracks_regions_or_status(title):
    assert whitelist(title) is True


@pytest.mark.parametrize('title', [
    '第十六届“蓝桥杯”全国软件和信息技术专业人才大赛',
    '2027年全国大学生第十八届数学竞赛报名',
    '关于 ＡＣＭ／ＩＣＰＣ 新生赛的通知',
    '华为　ＩＣＴ　大赛报名',
    'ＮＥＣＣＳ 报名通知',
    'ＣＵＭＣＭ 报名通知',
    '中国“互联网＋”大学生创新创业大赛报名',
    '“挑战杯”竞赛校内选拔报名',
    '中国机器人大赛报名',
    '全国大学生嵌入式芯片与系统设计大赛报名',
    '全国大学生电子商务“创新、创意及创业”挑战赛报名',
    '服创大赛报名通知',
    '“正大杯”大学生市场调查与分析大赛报名',
])
def test_common_aliases_and_typography_match(title):
    assert whitelist(title) is True


@pytest.mark.parametrize('title', [
    '篮球比赛报名', '网络安全知识竞赛报名', '软件创新大赛报名',
    '全国大学生物理竞赛报名', '长城杯报名', '集创赛报名', '工创赛报名',
    '中国大学生计算机设计大赛报名', '全国大学生集成电路创新创业大赛职业技能赛',
    '中国大学生工程实践与创新能力大赛报名', '超PCSPEXT实验室开放日',
    '全国大学生创新创业训练计划报名', '研究生数学建模竞赛报名',
    '超ICPCext实验室开放日', 'PNECCST创新赛报名',
])
def test_unlisted_or_ambiguous_competitions_do_not_match(title):
    assert whitelist(title) is False


@pytest.mark.parametrize('history', [
    '去年全国大学生数学建模竞赛取得优异成绩',
    '全国大学生数学建模竞赛往届获奖回顾',
    '历届蓝桥杯获奖情况',
    '上届华为ICT大赛精彩回顾',
    '上年度全国大学生英语竞赛获奖情况',
    '以往的全国大学生信息安全竞赛取得优异成绩',
    '去年，全国大学生数学建模竞赛取得优异成绩',
    '回顾往届：全国大学生数学建模竞赛获奖情况',
])
def test_only_historical_mentions_do_not_match(history):
    assert whitelist(history) is False
    assert whitelist('关于创新实验室招募的通知', history) is False


@pytest.mark.parametrize('title,content', [
    ('全国大学生数学建模竞赛报名', '去年篮球比赛取得佳绩。'),
    ('报名通知', '去年数学竞赛取得佳绩。现启动全国大学生数学建模竞赛报名。'),
    ('报名通知', '去年篮球比赛取得佳绩，现启动全国大学生数学建模竞赛报名。'),
    ('报名通知', '去年全国大学生数学建模竞赛取得佳绩，今年全国大学生数学建模竞赛开始报名。'),
    ('全国大学生数学建模竞赛报名——附往届获奖情况', ''),
])
def test_separate_history_does_not_hide_current_event(title, content):
    assert whitelist(title, content) is True


@pytest.mark.parametrize('body_status', ['title_only', 'unavailable', 'restricted', 'login_required'])
def test_untrusted_body_and_segments_cannot_supply_event_name(body_status):
    fields = {'body_status': body_status, 'segments': [
        {'location': 'attachment:1', 'text': '蓝桥杯大赛报名'},
    ]}
    assert whitelist('报名通知', '全国大学生数学建模竞赛报名', **fields) is False
    assert whitelist('华为ICT大赛报名', '非赛事正文', **fields) is True


@pytest.mark.parametrize('body_status', ['complete', 'partial', None])
def test_trusted_body_and_segments_can_supply_event_name(body_status):
    assert whitelist('报名通知', '全国大学生数学建模竞赛报名', body_status=body_status) is True
    assert whitelist('报名通知', body_status=body_status, segments=[
        {'location': 'attachment:1', 'text': '华为ICT大赛报名'},
    ]) is True


def test_only_passed_college_catalog_can_authorize_a_match():
    assert whitelist('蓝桥杯报名', catalog={}) is False
    math_only = {'C01': contests.CONTESTS['C01']}
    assert whitelist('全国大学生数学建模竞赛报名', catalog=math_only) is True
    assert whitelist('华为ICT大赛报名', catalog=math_only) is False
    own_catalog = {'C01': contests.Contest('校内摄影挑战赛', ('不纳入',) * 3)}
    assert whitelist('校内摄影挑战赛报名', catalog=own_catalog) is True
    assert whitelist('全国大学生数学建模竞赛报名', catalog=own_catalog) is False


def test_loose_matching_does_not_change_strict_recognition():
    payload = {'title': '全国大学生数学竞赛报名', 'body_status': 'title_only'}
    assert whitelist(payload['title']) is True
    strict = contests.match_contest(payload)
    assert strict['contest_id'] is None
    assert strict['contest_policy'] == 'unverified'
    assert strict['competition_matches'] == []


@pytest.mark.parametrize('content', [
    '本次报名不包含蓝桥杯。',
    '本次活动与全国大学生数学建模竞赛无关。',
    '本次活动与全国大学生数学建模竞赛没有关系。',
    '蓝桥杯与本次活动无关。',
    '全国大学生数学建模竞赛和本次报名没有关系。',
    '本次报名不含全国大学生数学建模竞赛。',
    '本次报名不涉及蓝桥杯。',
    '本次活动并非蓝桥杯报名。',
    '本次活动不是全国大学生数学建模竞赛。',
    '蓝桥杯不在本次报名范围内。',
    '本次报名不含蓝桥杯及全国大学生数学建模竞赛。',
])
def test_explicitly_unrelated_mentions_cannot_supply_whitelist_evidence(content):
    assert whitelist('校园棋艺大赛报名通知', content) is False


@pytest.mark.parametrize('content', [
    '本次活动与挑战杯全国大学生课外学术科技作品竞赛无关。',
    '本次活动与挑战杯中国大学生创业计划竞赛没有关系。',
    '挑战杯全国大学生课外学术科技作品竞赛与本次活动无关。',
])
def test_short_alias_cannot_bypass_denial_after_the_full_name(content):
    assert whitelist('校园棋艺大赛报名通知', content) is False


@pytest.mark.parametrize('current', ['本届', '本次', '当届'])
@pytest.mark.parametrize('template', [
    '{current}全国大学生数学建模竞赛报名时可参考往届作品。',
    '蓝桥杯{current}赛事报名时可参考历届获奖作品。',
    '{current}挑战杯全国大学生课外学术科技作品竞赛报名可参考往年作品。',
])
def test_current_registration_can_reference_historical_works(current, template):
    assert whitelist('报名通知', template.format(current=current)) is True


@pytest.mark.parametrize('content', [
    '去年全国大学生数学建模竞赛获得一等奖。',
    '去年蓝桥杯获得一等奖的同学可报名本次校园棋艺大赛。',
    '本次校园棋艺大赛邀请去年蓝桥杯获得一等奖的同学报名。',
    '去年蓝桥杯报名时参考了往届作品。',
])
def test_historical_awards_or_registration_do_not_supply_current_evidence(content):
    assert whitelist('校园活动通知', content) is False


@pytest.mark.parametrize('content', [
    '本次报名不包含蓝桥杯，但包含全国大学生数学建模竞赛。',
    '本次报名不包含蓝桥杯而是全国大学生数学建模竞赛。',
    '本次报名不包含蓝桥杯且包括全国大学生数学建模竞赛。',
    '本次报名与蓝桥杯无关但包含全国大学生数学建模竞赛。',
    '蓝桥杯不在本次报名范围内而全国大学生数学建模竞赛正常报名。',
])
def test_negation_is_scoped_to_the_named_event_not_another_affirmed_event(content):
    assert whitelist('报名通知', content) is True
    assert whitelist('报名通知', content, catalog={'A06': contests.CONTESTS['A06']}) is False
    assert whitelist('报名通知', content, catalog={'C01': contests.CONTESTS['C01']}) is True


@pytest.mark.parametrize('content', [
    '本次报名包含蓝桥杯但与全国大学生数学建模竞赛无关。',
    '蓝桥杯不收报名费。',
    '蓝桥杯不设艺术设计赛道。',
    '蓝桥杯暂停报名。',
])
def test_negative_details_do_not_deny_the_actual_event(content):
    assert whitelist('报名通知', content, catalog={'A06': contests.CONTESTS['A06']}) is True


NEW_CONTESTS = [
    ('A16', 'CCF-CSP 计算机软件能力认证报名'),
    ('AS06', '中国高校计算机大赛团体程序设计天梯赛报名'),
    ('AS07', '网络技术挑战赛报名'),
    ('N08', '全国大学生电子设计竞赛报名'),
    ('N09', '全国大学生物联网设计竞赛报名'),
    ('C17', '全国大学生机器人大赛 RoboMaster 报名'),
    ('N10', '“大唐杯”报名'),
    ('B05', '“外研社·国才杯”全国大学生外语能力大赛报名'),
    ('C18', '中国创新创业大赛报名'),
    ('A17', 'CCF CCSP 大学生计算机系统与程序设计竞赛报名'),
    ('A18', 'CCPC 中国大学生程序设计竞赛报名'),
    ('C19', '美国大学生数学建模竞赛报名'),
]


@pytest.mark.parametrize('contest_id,title', NEW_CONTESTS)
def test_new_contests_are_recognized_by_notices_and_whitelist(contest_id, title):
    from campus_backend.classification.competitions import recognize

    assert contests.match_contest({'title': title})['contest_id'] == contest_id
    assert whitelist(title, catalog={contest_id: contests.CONTESTS[contest_id]})
    assert recognize(title)['contest_id'] == contest_id


@pytest.mark.parametrize('title,expected,excluded_ids', [
    ('全国大学生信息安全竞赛作品赛报名', 'A11', ('A12',)),
    ('全国大学生信息安全竞赛攻防赛报名', 'A12', ('A11',)),
    ('全国大学生信息安全竞赛 CTF 报名', 'A12', ('A11',)),
    ('长城杯攻防 CTF 报名', None, ('A11', 'A12')),
    ('服创大赛 A 类校赛报名', 'C10', ('C11',)),
    ('服创大赛 B 类校赛选拔报名（限 2 队）', 'C11', ('C10',)),
    ('升华杯（大挑）报名', 'C06', ('C07',)),
    ('升华杯（小挑）报名', 'C07', ('C06',)),
    ('升华杯报名', None, ('C06', 'C07')),
    ('中国高校计算机大赛大数据挑战赛报名', 'AS05', ('AS06', 'AS07')),
    ('中国高校计算机大赛团体程序设计天梯赛报名', 'AS06', ('AS05', 'AS07')),
    ('中国高校计算机大赛 AIGC 创新赛报名', 'AS07', ('AS05', 'AS06')),
    ('中南大学软件创新大赛报名', 'A08', ('A09', 'AS01')),
    ('全国大学生软件创新大赛报名', 'A09', ('A08', 'AS01')),
    ('中国软件杯报名', 'AS01', ('A08', 'A09')),
    ('CSP 报名', 'A16', ('A17',)),
    ('CCSP 报名', 'A17', ('A16',)),
    ('ACM-ICPC 区域赛报名', 'A02', ('A18',)),
    ('CCPC 区域赛报名', 'A18', ('A02',)),
    ('全国大学生数学建模竞赛报名', 'C01', ('C19',)),
    ('ICM 报名', 'C19', ('C01',)),
    ('美赛报名', 'C19', ('C01',)),
    ('中国国际大学生创新大赛报名', 'C05', ('C18',)),
    ('中国创新创业大赛报名', 'C18', ('C05',)),
    ('大学生中国创新创业大赛报名', None, ('C18',)),
])
def test_shared_events_are_disambiguated(title, expected, excluded_ids):
    from campus_backend.classification.competitions import recognize

    payload = {'title': title}
    assert contests.match_contest(payload)['contest_id'] == expected
    assert recognize(title)['contest_id'] == expected
    assert all(contests.match_contest(payload, reviewed_id=contest_id)['contest_id'] != contest_id
               for contest_id in excluded_ids if expected is not None)


@pytest.mark.parametrize('contest_id', ['A15', 'C16', 'N05'])
def test_removed_ids_cannot_be_assigned_by_notice_review(contest_id):
    assert not contests.is_known_contest(contest_id)
    with pytest.raises(ValueError, match='不在竞赛主表'):
        contests.match_contest({'title': '竞赛报名通知'}, reviewed_id=contest_id)


@pytest.mark.parametrize('title,content,expected', [
    ('升华杯报名通知', '本届为课外学术科技作品竞赛。', 'C06'),
    ('升华杯报名通知', '请各学院准备创业计划书。', 'C07'),
    ('中国高校计算机大赛报名通知', '现开放大数据挑战赛报名。', 'AS05'),
    ('中国高校计算机大赛报名通知', '现开放网络技术挑战赛报名。', 'AS07'),
    ('全国大学生信息安全竞赛报名通知', '本赛为攻防竞赛。', 'A12'),
    ('服创大赛报名通知', '本次为 B 类校赛选拔。', 'C11'),
    ('服创大赛 A 类、B 类报名总通知', '', None),
])
def test_shared_families_can_use_track_evidence_from_the_body(title, content, expected):
    assert contests.match_contest({'title': title, 'content': content})['contest_id'] == expected


@pytest.mark.parametrize('title,expected', [
    ('大学生体育交流赛北美赛区报名', None),
    ('大学生体育交流赛南美赛区报名', None),
    ('大学生体育交流赛中美赛区报名', None),
    ('ICPC 北美赛区区域赛报名', 'A02'),
    ('全国大学生数学建模竞赛发布北美赛区交流安排', 'C01'),
    ('美赛报名', 'C19'),
    ('ICM 报名', 'C19'),
])
def test_us_math_modeling_alias_is_distinct_from_geographic_regions(title, expected):
    from campus_backend.classification.competitions import recognize

    payload = {'title': title}
    assert contests.match_contest(payload)['contest_id'] == expected
    assert recognize(title)['contest_id'] == expected
    assert whitelist(title, catalog={'C19': contests.CONTESTS['C19']}) is (expected == 'C19')
