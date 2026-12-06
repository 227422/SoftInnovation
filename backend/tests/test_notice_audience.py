"""Identity boundaries shared by the subscription and strict notification rules."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from campus_backend.notice_decisions.eligibility import audience_for
from campus_backend.notice_decisions.validation import Audience

COLLEGE = 'csu-college-70de3a80ef24d4d4'
IDENTITY = dict(school_id='csu', college_id=COLLEGE, major_id='major', grade=3,
                admission_year=2024)


def group(**changes):
    return dict(school_id='csu', college_ids=[], major_ids=[], grades=[],
                admission_years=[]) | changes


@pytest.mark.parametrize('text, grades, years', [
    ('面向计算机学院2024级本科生', [], [2024]),
    ('仅限中南大学大三本科生', [3], []),
    ('面向计算机学院2024级三年级本科生', [3], [2024]),
    ('面向全校七年级学生', [7], []),
])
def test_real_entry_separates_grade_and_admission_year(text, grades, years):
    result, _ = audience_for({'school_id': 'csu'}, [('html:body', text)])
    assert result is not None
    assert result[0]['grades'] == grades
    assert result[0]['admission_years'] == years


def test_graduation_year_does_not_become_admission_year():
    result, _ = audience_for({'school_id': 'csu'}, [('html:body', '面向计算机学院2024届毕业生')])
    assert result is None


def test_distinct_clauses_intersect_cohort_restrictions():
    result, _ = audience_for({'school_id': 'csu'}, [
        ('html:body', '面向全校2024级本科生。仅限计算机学院本科生。')])
    assert result == [group(college_ids=[COLLEGE], admission_years=[2024])]


def test_validator_serializes_old_missing_year_field_but_rejects_year_as_grade():
    old = group()
    del old['admission_years']
    assert Audience.model_validate(old).model_dump()['admission_years'] == []
    assert Audience.model_validate(group(admission_years=[2024])).admission_years == [2024]
    for bad in (group(grades=[2024]), group(admission_years=[3]), group(admission_years=[True])):
        with pytest.raises(ValidationError):
            Audience.model_validate(bad)


@pytest.mark.parametrize('audience, identity, expected', [
    (None, IDENTITY, 'unknown'),
    ([], IDENTITY, 'mismatch'),
    ([group()], IDENTITY, 'match'),
    ([group(grades=[3], admission_years=[2024])], IDENTITY, 'match'),
    ([group(grades=[2], admission_years=[2024])], IDENTITY, 'mismatch'),
    ([group(admission_years=[2025])], IDENTITY, 'mismatch'),
    ([group(admission_years=[2024])], IDENTITY | {'admission_year': None}, 'unknown'),
    ([group(college_ids=['other'], admission_years=[2024])], IDENTITY | {'admission_year': None}, 'mismatch'),
    ([group(grades=[2]), group(admission_years=[2024])], IDENTITY | {'admission_year': None}, 'unknown'),
    ([group(grades=[2]), group(admission_years=[2024])], IDENTITY, 'match'),
    ([group(grades=[2]), group(school_id='other')], IDENTITY, 'mismatch'),
])
def test_identity_group_logic_preserves_known_exclusions(audience, identity, expected):
    from campus_backend.notice_decisions.audience import audience_match
    assert audience_match(audience, identity) == expected


def test_legacy_year_requires_admission_evidence_and_keeps_other_restrictions():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    old = [dict(school_id='csu', college_ids=[COLLEGE], major_ids=[], grades=[2024])]
    untouched = deepcopy(old)
    normalized = normalize_audience(old, {'content': '面向计算机学院2024级本科生'})
    assert normalized == [group(college_ids=[COLLEGE], admission_years=[2024])]
    assert audience_match(normalized, IDENTITY | {'admission_year': 2025}) == 'mismatch'
    uncertain = normalize_audience(old, {'content': '面向计算机学院2024届毕业生'})
    assert audience_match(uncertain, IDENTITY) == 'unknown'
    assert audience_match(uncertain, IDENTITY | {'college_id': 'other'}) == 'mismatch'
    assert old == untouched


def test_legacy_missing_field_keeps_real_grades():
    from campus_backend.notice_decisions.audience import normalize_audience
    old = [dict(school_id='csu', college_ids=[], major_ids=[], grades=[3])]
    assert normalize_audience(old, {}) == [group(grades=[3])]


def test_legacy_unrelated_year_mention_is_not_identity_evidence():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    old = [dict(school_id='csu', college_ids=[COLLEGE], major_ids=[], grades=[2024])]
    normalized = normalize_audience(old, {'content': '面向计算机学院2024届毕业生。往届2024级学生曾参加活动。'})
    assert audience_match(normalized, IDENTITY) == 'unknown'


def test_published_decision_exposes_separate_identity_dimensions(app, monkeypatch):
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from notice_decision_samples import NOW, document, publish
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    doc = document('本科生奖学金申请通知',
                   '面向计算机学院2024级三年级本科生。现接受申请。请同学们认真阅读通知正文，'
                   '准备个人材料，核对个人信息，按时完成申请，后续审核结果将在学院网站公布。')
    publish(app, doc)
    decision = DecisionStore(app.state.session_factory).current('n1', now=NOW)
    assert decision['admission'] == 'eligible'
    assert decision['audience'] == [group(college_ids=[COLLEGE], grades=[3], admission_years=[2024])]
    assert Audience.model_validate(decision['audience'][0]).admission_years == [2024]


@pytest.mark.parametrize('text', [
    '面向计算机学院本科生。仅限2024届毕业生。',
    '面向计算机学院2024届毕业生。',
    '面向计算机学院本科生。另须通过资格审核。',
])
def test_partial_identity_keeps_college_exclusion_without_claiming_full_match(text):
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    payload = {'school_id': 'csu', 'content': text}
    wire, _ = audience_for(payload, [('body', text)])
    assert wire is None
    internal = normalize_audience(wire, payload)
    assert audience_match(internal, IDENTITY | {'college_id': 'other'}) == 'mismatch'
    assert audience_match(internal, IDENTITY) == 'unknown'
    assert all(row['admission_years'] == [] for row in internal)


@pytest.mark.parametrize('text', [
    '面向计算机学院本科生或2024届毕业生。',
    '面向计算机学院2024届毕业生或其他符合条件的学生。',
    '面向计算机学院本科生或面向2024届毕业生。',
])
def test_partial_identity_preserves_unknown_or_branch(text):
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    payload = {'school_id': 'csu', 'content': text}
    wire, _ = audience_for(payload, [('body', text)])
    assert wire is None
    internal = normalize_audience(wire, payload)
    assert audience_match(internal, IDENTITY | {'college_id': 'other'}) == 'unknown'


def test_partial_identity_does_not_treat_negated_college_or_year_as_positive():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    for text in ('面向计算机学院以外2024届毕业生。', '面向计算机学院非2024级本科生。'):
        internal = normalize_audience(None, {'school_id': 'csu', 'content': text})
        assert audience_match(internal, IDENTITY) == 'unknown'
    assert audience_match(normalize_audience(None, {
        'school_id': 'csu', 'content': '面向计算机学院非2024级本科生。'}),
        IDENTITY | {'college_id': 'other'}) == 'mismatch'


def test_partial_negated_major_keeps_college_but_does_not_require_that_major():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    internal = normalize_audience(None, {'school_id': 'csu',
        'content': '面向计算机学院计算机科学与技术专业以外的2024届毕业生。'})
    assert audience_match(internal, IDENTITY) == 'unknown'
    assert audience_match(internal, IDENTITY | {'college_id': 'other'}) == 'mismatch'


def test_partial_unknown_alternative_after_comma_is_not_discarded():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    internal = normalize_audience(None, {'school_id': 'csu',
        'content': '面向计算机学院本科生，或2024届毕业生。'})
    assert audience_match(internal, IDENTITY | {'college_id': 'other'}) == 'unknown'


def test_partial_conflicting_known_constraints_are_not_relaxed_to_unknown():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    internal = normalize_audience(None, {'school_id': 'csu',
        'content': '面向计算机学院三年级本科生。仅限二年级本科生。仅限2024届毕业生。'})
    assert audience_match(internal, IDENTITY) == 'mismatch'


def test_registry_only_college_constraint_is_internal_without_expanding_wire_directory():
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    payload = {'school_id': 'csu', 'content': '仅限人工智能学院全日制2024级本科生报名。'}
    wire, _ = audience_for(payload, [('body', payload['content'])])
    assert wire is None
    internal = normalize_audience(wire, payload)
    assert audience_match(internal, IDENTITY) == 'mismatch'
    assert audience_match(internal, IDENTITY | {'college_id': 'csu-ai'}) == 'unknown'


@pytest.mark.parametrize('text', [
    '面向计算机学院非全日制2024级本科生。',
    '面向计算机学院全日制非2024级本科生。',
    '面向计算机学院全日制2024届毕业生。',
    '面向计算机学院本科其他符合2024级条件的学生。',
])
def test_modifier_scan_does_not_turn_negative_or_unresolved_qualifiers_into_positive_year(text):
    from campus_backend.notice_decisions.audience import audience_match, normalize_audience
    internal = normalize_audience(None, {'school_id': 'csu', 'content': text})
    assert audience_match(internal, IDENTITY | {'admission_year': 2026}) == 'unknown'
    assert audience_match(internal, IDENTITY | {'college_id': 'other'}) == 'mismatch'
