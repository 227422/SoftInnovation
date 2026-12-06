"""Known publication ownership gates every student reading surface."""
import pytest

from campus_backend.subscriptions.query import student_visible

COLLEGE = 'csu-college-70de3a80ef24d4d4'
MATH_COLLEGE = 'csu-college-ef95aa5f181e72ab'
OWN = 'csu-cse-eabf451238db'
OTHER = 'csu-math-93923e71c42f'
SCHOOL = 'csu-bksy-26e95e730347'
IDENTITY = dict(school_id='csu', college_id=COLLEGE, grade=1, admission_year=2026)
UNCATALOGUED_COLLEGES = [
    ('csu-lari-c5fa94fc69df', '轻合金研究院'),
    ('csu-see-407a4112f172', '电气工程学院'),
    ('csu-ai-6d4b3bddb788', '人工智能学院'),
    ('csu-dii-2becde4fcb51', '邓迪国际学院'),
    ('csu-ngce-4afe897c9667', '国家卓越工程师学院'),
    ('csu-intl-d3dabd7fcf27', '国际教育学院'),
]


def visible(source_id, *, category='daily', identity=None, title='学生通知',
            content='面向中南大学全体本科生。', source_ids=(), audience=None, corrected=False):
    payload = dict(source_id=source_id, source_ids=list(source_ids), school_id='csu',
                   title=title, content=content, body_status='complete', segments=[])
    decision = dict(admission='eligible', category=category, audience=audience)
    return student_visible(decision, IDENTITY if identity is None else identity, payload, corrected=corrected)


@pytest.mark.parametrize('audience', [None, [dict(school_id='csu', college_ids=[COLLEGE],
                                               major_ids=[], grades=[], admission_years=[])]])
def test_corrected_audience_is_not_overridden_by_body(audience):
    assert visible(OWN, audience=audience, corrected=True, content='仅限数学与统计学院2024级本科生。')


def test_correction_does_not_bypass_empty_audience_or_source_gate():
    assert not visible(OWN, audience=[], corrected=True)
    assert not visible('unknown', corrected=True, category='competition', title='全国大学生数学建模竞赛报名')


@pytest.mark.parametrize('category', ['daily', 'employment', 'further_study'])
@pytest.mark.parametrize(('source', 'expected'), [(OWN, True), (OTHER, False), (SCHOOL, True),
                                                ('unknown', False), (None, False)])
def test_noncompetition_requires_own_or_known_school_source(category, source, expected):
    assert visible(source, category=category) is expected


@pytest.mark.parametrize('extra', [OWN, SCHOOL])
def test_noncompetition_accepts_any_known_qualifying_source(extra):
    assert visible(OTHER, source_ids=[OTHER, extra])


@pytest.mark.parametrize('source', ['csu-lari-c5fa94fc69df', 'csu-see-407a4112f172',
    'csu-ai-6d4b3bddb788', 'csu-dii-2becde4fcb51', 'csu-ngce-4afe897c9667',
    'csu-intl-d3dabd7fcf27', 'csu-xysm-4796551141ab'])
def test_unmapped_teaching_units_and_medical_school_are_not_school_wide(source):
    assert not visible(source)
    assert not visible(source, identity={'school_id': 'csu'})


@pytest.mark.parametrize(('source', 'unit_id'), [('csu-lari-c5fa94fc69df', 'csu-lari'),
    ('csu-see-407a4112f172', 'csu-see'), ('csu-ai-6d4b3bddb788', 'csu-ai'),
    ('csu-dii-2becde4fcb51', 'csu-dii'), ('csu-ngce-4afe897c9667', 'csu-ngce'),
    ('csu-intl-d3dabd7fcf27', 'csu-intl')])
def test_unmapped_teaching_units_keep_distinct_ownership(source, unit_id):
    assert visible(source, identity={'school_id': 'csu', 'college_id': unit_id})


@pytest.mark.parametrize(('source', 'expected'), [(OWN, False), (OTHER, False),
                                                (SCHOOL, True), ('unknown', False)])
def test_unknown_college_noncompetition_only_accepts_school_source(source, expected):
    assert visible(source, identity={'school_id': 'csu'}) is expected


@pytest.mark.parametrize(('source', 'expected'), [(OWN, True), (OTHER, False),
                                                (SCHOOL, False), ('unknown', False)])
def test_configured_college_requires_own_source_or_contest_whitelist(source, expected):
    assert visible(source, category='competition', title='校园棋艺竞赛报名') is expected


@pytest.mark.parametrize('college', [None, COLLEGE, MATH_COLLEGE])
@pytest.mark.parametrize('source', [None, '', 'unknown'])
def test_contest_whitelist_never_bypasses_unknown_or_empty_sources(college, source):
    assert not visible(source, category='competition', title='全国大学生数学建模竞赛报名',
                       identity={'school_id': 'csu', 'college_id': college})


@pytest.mark.parametrize(('college', 'source', 'expected'), [
    (None, OWN, False), (None, OTHER, False), (None, SCHOOL, True),
    (MATH_COLLEGE, OWN, False), (MATH_COLLEGE, OTHER, True), (MATH_COLLEGE, SCHOOL, True),
])
@pytest.mark.parametrize('title', ['校园棋艺竞赛报名', '全国大学生数学建模竞赛报名'])
def test_unconfigured_college_contests_require_own_or_school_source(college, source, expected, title):
    assert visible(source, category='competition', title=title,
                   identity={'school_id': 'csu', 'college_id': college}) is expected


def test_registered_source_must_belong_to_identity_school():
    assert not student_visible(dict(admission='eligible', category='competition', audience=None),
        {'school_id': 'other', 'college_id': COLLEGE},
        {'source_id': SCHOOL, 'title': '全国大学生数学建模竞赛报名', 'content': ''})


def test_unknown_primary_can_use_known_secondary_source():
    assert visible('unknown', source_ids=[OTHER], category='competition',
                   title='全国大学生数学建模竞赛报名')
    assert visible(None, source_ids=[SCHOOL], category='competition', identity={'school_id': 'csu'})


@pytest.mark.parametrize('source', [OTHER, SCHOOL])
def test_listed_contest_can_cross_source_boundary(source):
    assert visible(source, category='competition', title='全国大学生数学建模竞赛报名')


@pytest.mark.parametrize('content', ['仅限数学与统计学院本科生。', '仅限大四学生。', '仅限2024级本科生。'])
def test_explicit_body_restriction_beats_contest_whitelist_even_with_stored_broad_audience(content):
    broad = [dict(school_id='csu', college_ids=[], major_ids=[], grades=[], admission_years=[])]
    assert not visible(SCHOOL, category='competition', title='全国大学生数学建模竞赛报名',
                       content=content, audience=broad)


@pytest.mark.parametrize('content', ['仅限本院本科生报名。', '参赛对象：我院本科生。'])
def test_relative_college_is_bound_to_publisher_before_contest_whitelist(content):
    assert not visible(OTHER, source_ids=[OTHER, OWN], category='competition',
                       title='全国大学生数学建模竞赛报名', content=content)
    assert visible(OWN, category='competition', title='全国大学生数学建模竞赛报名', content=content)


def test_relative_college_preserves_explicit_alternative_for_current_student():
    assert visible(OTHER, category='competition', title='全国大学生数学建模竞赛报名',
                   content='仅限本院本科生或计算机学院本科生。')


def test_relative_uncatalogued_college_cannot_use_whitelist_to_escape_restriction():
    assert not visible('csu-intl-d3dabd7fcf27', category='competition',
                       title='全国大学生数学建模竞赛报名', content='仅限本院本科生。')


@pytest.mark.parametrize(('source', 'name'), UNCATALOGUED_COLLEGES)
@pytest.mark.parametrize('audience', [None, [dict(school_id='csu', college_ids=[], major_ids=[],
                                               grades=[], admission_years=[])]])
def test_explicit_uncatalogued_college_restriction_overrides_whitelist(source, name, audience):
    assert not visible(source, category='competition', title='全国大学生数学建模竞赛报名',
                       content=f'仅限{name}学生报名。', audience=audience)
    assert not visible(source, category='competition', title='全国大学生数学建模竞赛报名',
                   content=f'仅限{name}学生报名。', audience=audience,
                   identity=IDENTITY | {'college_id': None})


@pytest.mark.parametrize(('source', 'name'), UNCATALOGUED_COLLEGES)
@pytest.mark.parametrize('reference', ['本院', '我院', 'full_name'])
def test_uncatalogued_college_restriction_preserves_explicit_or(source, name, reference):
    reference = name if reference == 'full_name' else reference
    assert visible(source, category='competition', title='全国大学生数学建模竞赛报名',
                   content=f'仅限{reference}学生或计算机学院学生报名。')


@pytest.mark.parametrize(('qualification', 'field'), [('2024级', 'admission_year'), ('大四', 'grade')])
@pytest.mark.parametrize('modifier', ['全日制', '本科', '全日制本科', '在读本科', '普通全日制本科', '全体在校本科'])
def test_qualifiers_before_known_grade_or_cohort_do_not_erase_exclusion(qualification, field, modifier):
    content = f'仅限{modifier}{qualification}学生报名。'
    assert not visible(SCHOOL, category='competition', title='全国大学生数学建模竞赛报名', content=content)
    assert visible(SCHOOL, category='competition', title='全国大学生数学建模竞赛报名', content=content,
                   identity=IDENTITY | {field: None})


@pytest.mark.parametrize('content', [
    '仅限全日制计算机学院2024级本科生报名。',
    '仅限计算机学院全日制本科2024级学生报名。',
    '仅限计算机学院全日制2024级本科大四学生报名。',
])
def test_qualifiers_between_college_grade_and_cohort_keep_all_known_constraints(content):
    assert not visible(OWN, category='competition', title='全国大学生数学建模竞赛报名', content=content)


def test_qualified_identity_or_branches_remain_alternatives():
    assert visible(SCHOOL, category='competition', title='全国大学生数学建模竞赛报名',
                   content='仅限全日制2024级本科生或计算机学院本科2026级学生报名。')
    assert visible(SCHOOL, category='competition', title='全国大学生数学建模竞赛报名',
                   content='仅限全日制2024级本科生，或计算机学院本科2026级学生报名。')


@pytest.mark.parametrize(('source', 'name'), UNCATALOGUED_COLLEGES)
def test_college_and_year_cannot_be_borrowed_from_separate_or_branches(source, name):
    assert not visible(source, category='competition', title='全国大学生数学建模竞赛报名',
                       content=f'仅限{name}2026级学生或计算机学院2024级学生报名。')


@pytest.mark.parametrize('content', [
    '仅限全日制2024级本科生报名。',
    '仅限本科大四学生报名。',
])
def test_review_examples_reject_explicit_mismatched_student_identity(content):
    assert not visible('csu-ai-6d4b3bddb788', category='competition',
                       title='全国大学生数学建模竞赛报名', content=content)


def test_persisted_context_uses_all_sources_without_changing_original(app):
    from test_subscriptions import insert, NOW
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from campus_backend.notices.persistence.models import Notice, NoticeSource, NoticeVersion
    from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore
    insert(app, 'multi-source')
    with app.state.session_factory.begin() as db:
        db.get(Notice, 'multi-source').source_id = OTHER
        version = db.get(NoticeVersion, ('multi-source', 'v1'))
        version.document = version.document | {'payload': version.document['payload'] | {'source_id': OTHER}}
        db.add_all([NoticeSource(notice_id='multi-source', source_id=OTHER),
                    NoticeSource(notice_id='multi-source', source_id=OWN)])
    context = DecisionStore(app.state.session_factory).subscription_context('multi-source', now=NOW)
    assert set(context['document']['payload'].get('source_ids', [])) == {OTHER, OWN}
    assert student_visible(context['decision'], IDENTITY, context['document']['payload'])
    record = SQLAlchemyNoticeStore(app.state.session_factory).get('multi-source')
    assert set(record['document']['payload'].get('source_ids', [])) == {OTHER, OWN}
    with app.state.session_factory() as db:
        assert 'source_ids' not in db.get(NoticeVersion, ('multi-source', 'v1')).document['payload']


def test_all_reading_surfaces_share_sources_contests_and_explicit_exclusions(app, client):
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    from campus_backend.notices.persistence.models import NoticeSource
    from test_notice_v2_api import BASE, follow, ids, notice, setup
    from test_notice_v2_boundaries import update_document
    from test_notice_read_api import write as mark_read
    auth = setup(app, client)
    cases = [
        ('own-daily', OWN, 'daily', '奖学金通知', True),
        ('school-daily', SCHOOL, 'daily', '奖学金通知', True),
        ('other-daily', OTHER, 'daily', '奖学金通知', False),
        ('unknown-daily', 'unknown', 'daily', '奖学金通知', False),
        ('multi-daily', OTHER, 'daily', '奖学金通知', True),
        ('own-contest', OWN, 'competition', '校园棋艺赛报名', True),
        ('other-contest', OTHER, 'competition', '校园棋艺赛报名', False),
        ('school-contest', SCHOOL, 'competition', '校园棋艺赛报名', False),
        ('listed-contest', OTHER, 'competition', '全国大学生数学建模竞赛报名', True),
        ('restricted-contest', OTHER, 'competition', '全国大学生数学建模竞赛报名', False),
    ]
    for key, source, category, title, allowed in cases:
        notice(app, key, source_id=source, category=category)
        update_document(app, key, title=title,
                        content='仅限本院本科生。' if key == 'restricted-contest' else '面向中南大学全体本科生。')
    with app.state.session_factory.begin() as db:
        db.add(NoticeSource(notice_id='multi-daily', source_id=OWN))
        # This body restriction is an automatic decision, not a manual override.
        db.get(DecisionRow, ('restricted-contest', 'v1')).corrected = False
    expected = {key for key, _, _, _, allowed in cases if allowed}
    for path in ['/v1/me/notices', BASE, BASE+'?view=browse']:
        assert set(ids(client.get(path))) == expected
    for key, _, _, _, allowed in cases:
        expected_status = 200 if allowed else 404
        assert client.get(BASE+'/'+key).status_code == expected_status
        assert client.get('/v1/me/notices/'+key).status_code == expected_status
        assert follow(client, auth, key).status_code == expected_status
        assert mark_read(client, auth, True, key).status_code == expected_status
    assert set(ids(client.get(BASE+'?view=following'))) == expected
    assert set(ids(client.get('/v1/me/follows'))) == expected


@pytest.mark.parametrize('category', ['daily', 'competition'])
def test_browse_without_college_returns_only_school_source_without_profile_error(app, client, category):
    from test_notice_v2_api import BASE, follow, ids, notice, setup
    from test_notice_v2_boundaries import update_document
    from test_notice_read_api import write as mark_read
    auth = setup(app, client, complete=False)
    for key, source in [('own', OWN), ('other', OTHER), ('school', SCHOOL), ('unknown', 'unknown')]:
        notice(app, key, source_id=source, category=category)
        if category == 'competition':
            update_document(app, key, title='全国大学生数学建模竞赛报名')
        status = 200 if source == SCHOOL else 404
        assert client.get(BASE+'/'+key).status_code == status
        assert client.get('/v1/me/notices/'+key).status_code == status
        assert follow(client, auth, key).status_code == status
        assert mark_read(client, auth, True, key).status_code == status
    for path in ['/v1/me/notices', BASE+'?view=browse']:
        assert ids(client.get(path)) == ['school']
    assert ids(client.get(BASE+'?view=following')) == ['school']
    assert ids(client.get('/v1/me/follows')) == ['school']
    assert client.get(BASE).status_code == 422


@pytest.mark.parametrize(('source', 'expected'), [(OTHER, []), (SCHOOL, ['test-notice'])])
def test_legacy_v1_without_decision_snapshot_obeys_unknown_college_gate(app, source, expected):
    from campus_backend.notices.service import list_notices
    from test_notice_api import seed_notice
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    store = seed_notice(app, source_id=source)
    with app.state.session_factory.begin() as db:
        db.delete(db.get(DecisionRow, ('test-notice', 'v1')))
    # Pre-snapshot versions use the same school-only fallback for unknown college.
    page = list_notices(store, None, now=app.state.clock())
    assert [row['notice_id'] for row in page['items']] == expected
