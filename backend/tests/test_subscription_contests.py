"""College badges use current policy while direction matches remain independent."""
import pytest

COLLEGE = 'csu-college-70de3a80ef24d4d4'


def features(contest='C01', *, title='2026年全国大学生数学建模竞赛报名',
             content='', prefs=('professional',), policies=(), college=COLLEGE,
             category='competition', edition=None, body_status='complete'):
    from campus_backend.subscriptions.contests import contest_features
    return contest_features(
        {'college_id': college, 'competition_preferences': list(prefs)},
        {'category': category, 'contest_id': contest, 'contest_policy': 'unverified',
         'competition_matches': []},
        {'title': title, 'content': content, 'body_status': body_status},
        policies, edition=edition,
    )


def policy(contest='C01', edition='2026', **overrides):
    return {'contest_id': contest, 'edition': edition, 'policy_status': 'confirmed',
            'basis': 'comprehensive_assessment', 'source_url': 'https://csu.edu.cn/policy',
            'reason': '本届全部赛道获奖学生按奖项等级认定。', **overrides}


def test_unverified_policy_does_not_clear_independent_q4_match():
    result = features()
    assert result == {'contest_badge': {'college_id': COLLEGE, 'contest_id': 'C01',
                                      'status': 'unverified', 'label': '在册待核'},
                      'q4_match': True}


def test_current_policy_changes_badge_without_changing_direction():
    old = features(policies=[policy(edition='2025')])
    current = features(policies=[policy()])
    withdrawn = features(policies=[policy(policy_status='unverified')])
    assert old['contest_badge']['status'] == 'unverified'
    assert current['contest_badge']['status'] == 'confirmed'
    assert current['contest_badge']['label'] == '本院已核实'
    assert withdrawn['contest_badge']['status'] == 'unverified'
    assert all(result['q4_match'] for result in (old, current, withdrawn))


@pytest.mark.parametrize('prefs,want', [([], False), (['benefit'], False),
                                      (['benefit', 'broad'], True), (['q4_4'], False)])
def test_direction_union_and_no_preference(prefs, want):
    assert features(prefs=prefs)['q4_match'] is want


@pytest.mark.parametrize('kwargs', [dict(contest=None), dict(contest='not-in-table'),
                                    dict(college='other-college'), dict(category='daily')])
def test_non_college_or_non_contest_has_no_features(kwargs):
    assert features(**kwargs) == {'contest_badge': None, 'q4_match': False}


def test_q4_uses_master_categories_without_retaining_old_track_limits():
    result = features('C05', title='2026年中国国际大学生创新大赛报名')
    assert result['contest_badge']['status'] == 'unverified'
    assert result['q4_match'] is True
    assert features('C05', title='2026年中国国际大学生创新大赛报名',
                    prefs=['benefit', 'broad'])['q4_match'] is False


def test_policy_narrowed_to_track_needs_actual_track_evidence():
    record = policy('C05', reason='仅适用于技术赛道，获奖学生按奖项等级认定。')
    absent = features('C05', title='2026年中国国际大学生创新大赛报名', policies=[record])
    present = features('C05', title='2026年中国国际大学生创新大赛报名',
                       content='本届人工智能赛道接受学生报名。', policies=[record])
    assert absent['contest_badge']['status'] == 'unverified'
    assert present['contest_badge']['status'] == 'confirmed'


def test_reviewed_edition_is_used_but_cannot_override_printed_conflict():
    assert features(title='全国大学生数学建模竞赛报名', edition='2026',
                    policies=[policy()])['contest_badge']['status'] == 'confirmed'
    assert features(edition='2025', policies=[policy(edition='2025')])['contest_badge']['status'] == 'unverified'


def test_legacy_english_contest_becomes_confirmed_only_with_current_policy():
    args = dict(contest='B01', title='2027年全国大学生英语竞赛C类报名', prefs=['benefit'])
    assert features(**args)['contest_badge']['status'] == 'unverified'
    assert features(**args, policies=[policy('B01', '2027')])['contest_badge']['status'] == 'confirmed'
    assert features(**args)['q4_match'] is True


def test_known_conflicting_subject_cannot_inherit_badge_or_q4():
    assert features(title='2026年全国大学生英语竞赛C类报名') == {
        'contest_badge': None, 'q4_match': False}


def test_unreadable_body_cannot_supply_technical_policy_evidence():
    record = policy('C05', reason='仅适用于技术赛道，获奖学生按奖项等级认定。')
    result = features('C05', title='2026年中国国际大学生创新大赛报名',
                      content='人工智能赛道接受学生报名。', body_status='title_only', policies=[record])
    assert result['contest_badge']['status'] == 'unverified'
    assert result['q4_match'] is True


def test_stale_decision_policy_and_matches_cannot_override_authoritative_sources():
    from campus_backend.subscriptions.contests import contest_features
    result = contest_features(
        {'college_id': COLLEGE, 'competition_preferences': ['benefit']},
        {'category': 'competition', 'contest_id': 'C01', 'contest_policy': 'confirmed',
         'competition_matches': ['benefit']},
        {'title': '2026年全国大学生数学建模竞赛报名'}, [],
    )
    assert result['contest_badge']['status'] == 'unverified'
    assert result['q4_match'] is False


@pytest.mark.parametrize('cid,title', [
    ('A16', 'CCF-CSP 计算机软件能力认证报名'),
    ('AS06', '中国高校计算机大赛团体程序设计天梯赛报名'),
    ('AS07', '网络技术挑战赛报名'),
    ('N08', '全国大学生电子设计竞赛报名'),
    ('N09', '全国大学生物联网设计竞赛报名'),
    ('C17', '全国大学生机器人大赛 RoboMaster 报名'),
    ('N10', '大唐杯报名'),
    ('B05', '外研社·国才杯全国大学生外语能力大赛报名'),
    ('C18', '中国创新创业大赛报名'),
    ('A17', 'CCF CCSP 大学生计算机系统与程序设计竞赛报名'),
    ('A18', 'CCPC 中国大学生程序设计竞赛报名'),
    ('C19', '美国大学生数学建模竞赛报名'),
])
def test_new_contest_has_unverified_badge_and_category_highlight(cid, title):
    direction = 'broad' if cid in {'B05', 'C17'} else 'professional'
    result = features(cid, title=title, prefs=[direction])
    assert result == {
        'contest_badge': {'college_id': COLLEGE, 'contest_id': cid,
                          'status': 'unverified', 'label': '在册待核'},
        'q4_match': True,
    }
