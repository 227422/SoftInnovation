"""模块三：开放状态、适用对象、赛事识别与判定契约。"""
import pytest

from campus_backend.classification.audience_scope import evaluate_audience
from campus_backend.classification.competitions import entries, recognize
from campus_backend.classification.opening import evaluate_opening
from campus_backend.classification.verdict import build_verdict

NOW = '2026-12-01T10:00:00+08:00'


def notice(title='通知', content='', status='complete'):
    return {'title': title, 'content': content, 'body_status': status}


def facts(registration=None, event=None):
    return {'registration_deadline': registration or {'status': 'unknown'},
            'event_end': event or {'status': 'unknown'}}


def known(value, evidence='原文日期', precision='date'):
    return {'status': 'known', 'value': value, 'precision': precision, 'evidence': evidence}


# 开放状态：报名截止优先，其次是学生办理截止，最后才是活动结束。
def test_registration_deadline_decides_before_event_end():
    result = evaluate_opening(notice(), facts=facts(known('2026-12-03'), known('2026-12-20')), now=NOW)
    assert result['state'] == 'open'
    assert result['basis'] == 'registration'
    assert result['closes_at'] == '2026-12-03T23:59:59+08:00'


def test_passed_registration_deadline_is_closed():
    result = evaluate_opening(notice(), facts=facts(known('2026-11-20')), now=NOW)
    assert result['state'] == 'closed'
    assert result['closes_at'].startswith('2026-11-20')


def test_event_end_alone_cannot_claim_the_item_is_open():
    """活动还没结束，报名可能早截止了：只能给 unknown，但要留住结束时间。"""
    result = evaluate_opening(notice(), facts=facts(event=known('2026-12-20')), now=NOW)
    assert result['state'] == 'unknown'
    assert result['basis'] == 'event'
    assert result['closes_at'].startswith('2026-12-20')


def test_finished_event_is_closed_even_without_registration_date():
    result = evaluate_opening(notice(), facts=facts(event={'status': 'ended', 'evidence': '已于11月30日结束'}), now=NOW)
    assert result['state'] == 'closed'
    assert result['reason'] == '原文写明事项已结束'


def test_title_only_notice_never_claims_open():
    result = evaluate_opening(notice(status='title_only'), facts=facts(known('2026-12-03')), now=NOW)
    assert result['state'] == 'unknown'
    assert result['closes_at'] is None


def test_conflicting_registration_dates_stay_unknown():
    conflict = {'status': 'ambiguous', 'evidence': '两个不同日期'}
    result = evaluate_opening(notice(), facts=facts(conflict), now=NOW)
    assert result['state'] == 'unknown'
    assert '冲突' in result['reason']


# 适用对象：学院/专业要换成目录编号，没查清就交 null，不拿空数组冒充全校。
def test_audience_maps_college_name_to_catalog_id():
    result = evaluate_audience(notice(content='面向计算机学院本科生，报名截止12月5日。'))
    assert result['audience'] == [{'school_id': 'csu', 'college_ids': ['csu-college-70de3a80ef24d4d4'],
                                   'major_ids': [], 'grades': [], 'admission_years': []}]


def test_audience_keeps_cohort_year_separate_from_grade():
    result = evaluate_audience(notice(content='本通知面向计算机学院2024级本科生。'))
    assert result['audience'][0]['grades'] == []
    assert result['audience'][0]['admission_years'] == [2024]


def test_legacy_audience_path_keeps_current_grade():
    result = evaluate_audience(notice(content='本通知面向计算机学院大三本科生。'))
    assert result['audience'][0]['grades'] == [3]
    assert result['audience'][0]['admission_years'] == []


def test_legacy_audience_path_does_not_guess_graduation_year():
    result = evaluate_audience(notice(content='本通知面向计算机学院2024届本科毕业生。'))
    assert result['audience'] is None


def test_unrestricted_school_wide_uses_empty_arrays():
    """官网明说全校学生都能参加时，空数组才名副其实。"""
    result = evaluate_audience(notice(content='全校本科生均可参加。'))
    assert result['audience'] == [{'school_id': 'csu', 'college_ids': [], 'major_ids': [], 'grades': [],
                                   'admission_years': []}]


def test_missing_declaration_returns_null_not_school_wide():
    result = evaluate_audience(notice(content='请各学院按时报送材料。'))
    assert result['audience'] is None
    assert '明确' in result['reason']


def test_college_outside_catalog_is_not_fabricated():
    result = evaluate_audience(notice(content='面向霍格沃茨学院学生。'))
    assert result['audience'] is None
    assert '目录' in result['reason']


def test_narrow_groups_are_not_relaxed_by_generic_population():
    """同时出现具体学院和泛称"本科生"时，泛称不能把限制放宽成全校。"""
    result = evaluate_audience(notice(content='本通知面向计算机学院本科生。全体本科生请注意。'))
    assert all(row['college_ids'] for row in result['audience'])


# 赛事识别：只在标题里认，正文提到的赛事不算数。
def test_compatibility_table_covers_exactly_the_active_master_and_agrees_on_q4():
    from campus_backend.notice_decisions.contests import CONTESTS
    from campus_backend.schedule.catalog import competitions, entries_by_id, legacy_names, load_master

    active = entries_by_id()
    compatible = {entry['id']: entry for entry in entries()}
    assert load_master()['counts']['total_retained'] == len(competitions()) == len(active) == 37
    assert set(active) == set(compatible) == set(CONTESTS)
    assert {entry['contest_id'] for entry in competitions() if entry['is_new']} == {
        'A16', 'AS06', 'AS07', 'N08', 'N09', 'C17', 'N10', 'B05', 'C18', 'A17', 'A18', 'C19',
    }
    assert set(legacy_names()) == {'A15', 'C16', 'N05'}
    assert {cid for cid, entry in compatible.items() if entry['policy'] == 'confirmed'} == {'A08'}
    for cid, entry in active.items():
        assert {key for key, value in compatible[cid]['matches'].items() if value == 'yes'} == set(entry['categories'])
        assert {key for key, value in zip(('benefit', 'professional', 'broad'), CONTESTS[cid].q4)
                if value == '纳入'} == set(entry['categories'])


def test_school_and_national_software_contest_are_distinguished():
    school = recognize('关于举办第十六届中南大学大学生软件创新大赛暨第二十届全国大学生软件创新大赛选拔赛的通知')
    assert (school['status'], school['contest_id']) == ('matched', 'A08')
    national = recognize('关于组织参加第二十届全国大学生软件创新大赛的通知')
    assert (national['status'], national['contest_id']) == ('matched', 'A09')


def test_unresolvable_stage_keeps_contest_id_empty():
    result = recognize('软件创新大赛报名通知')
    assert result['status'] == 'ambiguous'
    assert result['contest_id'] is None
    assert result['candidates'] == ['A08', 'A09']


def test_contest_mentioned_only_in_body_is_not_a_match():
    """奖学金评定正文里提到往届赛事，不能因此认成竞赛。"""
    result = recognize('关于做好2025-2026学年国家奖学金评定工作的通知', '获奖情况包括数学建模竞赛、挑战杯等。')
    assert result['status'] == 'unknown'


def test_contest_outside_the_table_is_listed_as_unlisted():
    result = recognize('关于举办第十一届中南大学虚拟仿真设计大赛的通知')
    assert result['status'] == 'unlisted'
    assert result['contest_id'] is None


def test_unverified_policy_yields_no_direction():
    """认定没核实的，即使认出编号也不给方向。"""
    result = recognize('2026年全国大学生数学建模竞赛报名')
    assert result['contest_id'] == 'C01'
    assert result['policy'] == 'unverified'
    assert result['matches'] == []


def test_confirmed_row_reports_q4_directions():
    result = recognize('关于举办第十六届中南大学大学生软件创新大赛的通知')
    assert result['policy'] == 'confirmed'
    assert result['matches'] == ['benefit', 'professional']


# 判定契约：八个字段同源同版本，可重判。
def document():
    return {'notice_id': 'n1', 'content_version': 'v1', 'payload': notice('关于选课的通知')}


def payload(**overrides):
    base = {'admission': {'status': 'eligible', 'reason': '已取得可判定正文', 'evidence': [], 'rules_version': '1.0'},
            'audience_scope': {'audience': [{'school_id': 'csu', 'college_ids': [], 'major_ids': [], 'grades': []}],
                               'groups': [], 'rules_version': '1.0'},
            'opening': {'state': 'open', 'closes_at': '2026-12-03T17:00:00+08:00', 'evidence': '报名截止12月3日',
                        'rules_version': '1.0'},
            'contest_hint': {'contest_id': 'C01', 'policy': 'unverified', 'matches': [], 'table_version': '1.0'}}
    base.update(overrides)
    return base


def test_verdict_carries_the_eight_fields():
    verdict = build_verdict(document(), payload())
    assert verdict['admission'] == 'eligible'
    assert verdict['category'] == 'daily'
    assert verdict['contest_id'] is None
    assert verdict['contest_policy'] == 'not_applicable'
    assert verdict['competition_matches'] == []
    assert verdict['open_state'] == 'open'
    assert verdict['closes_at'] == '2026-12-03T17:00:00+08:00'
    assert verdict['version'] == 1
    assert len(verdict['digest']) == 16


def test_non_competition_never_hands_out_a_contest_id():
    """日常通知即使附带赛事线索，也不能取得赛事编号。"""
    verdict = build_verdict(document(), payload(), contest={'contest_id': 'C01', 'policy': 'confirmed',
                                                           'matches': ['professional'], 'table_version': '1.0'})
    assert verdict['contest_id'] is None
    assert verdict['competition_matches'] == []


def test_excluded_notice_gets_no_audience_and_no_contest():
    verdict = build_verdict(document(), payload(admission={'status': 'excluded', 'reason': '仅限教职工',
                                                           'evidence': [], 'rules_version': '1.0'}))
    assert verdict['category'] is None
    assert verdict['audience'] is None
    assert verdict['contest_policy'] == 'not_applicable'


def test_verdict_version_bumps_only_when_content_changes():
    first = build_verdict(document(), payload())
    assert build_verdict(document(), payload(), previous=first)['version'] == 1
    changed = build_verdict(document(), payload(opening={'state': 'closed', 'closes_at': None, 'rules_version': '1.0'}),
                            previous=first)
    assert changed['version'] == 2


def test_verdict_reports_component_versions():
    verdict = build_verdict(document(), payload())
    assert verdict['components']['admission'] == '1.0'
    assert verdict['components']['category']


@pytest.mark.parametrize('state', ['open', 'closed', 'unknown'])
def test_open_state_is_passed_through(state):
    verdict = build_verdict(document(), payload(opening={'state': state, 'closes_at': None, 'rules_version': '1.0'}))
    assert verdict['open_state'] == state


def test_verdict_rejects_unsupported_manual_category():
    with pytest.raises(ValueError, match='category'):
        build_verdict(document(), payload(), category='unsupported')
