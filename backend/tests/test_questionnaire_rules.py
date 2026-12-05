"""Questionnaire micro-adjustments through real saves and public projections."""
from dataclasses import replace

import pytest

from campus_backend.core.errors import AppError
from campus_backend.profile.ports import ProfileRecord
from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.projection import project
from test_profile import account as register_account
from test_questionnaire import account, body, save, PATH

SPACE = '\t\n\v\f\r \x85\xa0\u1680' + ''.join(chr(i) for i in range(0x2000, 0x200b)) + '\u2028\u2029\u202f\u205f\u3000'


def test_unsure_direction_preserves_q3_and_explicit_research_opt_out_clears():
    catalog = load_questionnaire_catalog()
    base = {'q3': ['q3_1', 'q3_2']}
    initial = project(catalog, base, {})['for_community']
    assert project(catalog, base | {'q6': ['q6_5']}, {})['for_community'] == initial
    assert 'research' in initial['topic_tags']
    assert 'research' not in project(catalog, base | {'q5': ['q5_3']}, {})['for_community']['topic_tags']


@pytest.mark.parametrize('year', [None, 2024])
def test_notice_projection_always_emits_independent_admission_year(year):
    identity = {'grade': 2} | ({'admission_year': year} if year else {})
    actual = project(load_questionnaire_catalog(), {}, identity)['for_notices']
    assert actual['grade'] == 2
    assert actual['admission_year'] == year


@pytest.mark.parametrize('raw,want', [
    (SPACE, None), (SPACE + '学\u3000习' + SPACE, '学\u3000习'),
    ('\x1c学习\x1c', '\x1c学习\x1c'), ('\u200b学习\u200b', '\u200b学习\u200b'),
    (SPACE * 10 + '😀' * 60 + SPACE * 10, '😀' * 60), ('e\u0301' * 30, 'e\u0301' * 30),
])
def test_signature_exact_whitespace_and_codepoint_limits(client, raw, want):
    auth = account(client)
    response = save(client, auth, body(signature=raw))
    assert response.status_code == 200, response.text
    assert response.json()['signature'] == want


@pytest.mark.parametrize('raw', ['字' * 61, '😀' * 61, 'e\u0301' * 30 + 'a'])
def test_overlong_signature_rejects_answers_and_signature_atomically(client, raw):
    auth = account(client)
    response = save(client, auth, body(signature=raw, answers={'q2': ['q2_1']}))
    assert response.status_code == 422
    assert client.get(PATH).json()['version'] == 0
    assert client.get(PATH).json()['answers']['q2'] == []


@pytest.mark.parametrize('payload', [body(signature='签名'), body(answers={'q2': ['q2_1']})])
def test_missing_profile_blocks_save_but_not_read(client, payload):
    auth = register_account(client)
    response = save(client, auth, payload)
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'profile_incomplete'
    assert client.get(PATH).status_code == 200
    assert client.get(PATH).json()['version'] == 0


@pytest.mark.parametrize('field', ['school_id', 'college_id', 'major_id', 'grade'])
@pytest.mark.parametrize('representation', ['dict', 'record'])
def test_each_missing_education_field_is_rejected(field, representation):
    from campus_backend.profile.service import require_complete_profile
    values = dict(school_id='csu', school_name='中南大学', college_id='college', college_name='学院',
                  major_id='major', major_name='专业', grade=2, version=1)
    if representation == 'dict':
        complete = values.copy()
        incomplete = values | {field: None}
    else:
        complete = ProfileRecord(**values)
        incomplete = replace(complete, **{field: None})
    assert require_complete_profile(complete) is complete
    with pytest.raises(AppError) as failure:
        require_complete_profile(incomplete)
    assert failure.value.code == 'profile_incomplete'
    assert failure.value.status_code == 422


@pytest.mark.parametrize('nickname,want', [(None, '校园同学'), ('\u3000\t', '校园同学'), ('同学甲', '同学甲')])
def test_public_author_uses_only_persisted_public_nickname(client, db, nickname, want):
    from campus_backend.auth.models import User
    from campus_backend.questionnaire.persistence.repository import SQLAlchemyQuestionnaireStore
    from campus_backend.questionnaire.service import public_author
    auth = account(client)
    user_id = auth['user']['id']
    user = db.get(User, user_id)
    user.nickname = nickname
    db.commit()
    card = public_author(SQLAlchemyQuestionnaireStore(db), user_id)
    assert card == {'author_id': user_id, 'nickname': want, 'signature': None}
    assert user.email not in str(card)


def test_gate_is_enforced_inside_service_before_idempotent_replay(client, db):
    from campus_backend.profile.models import StudentProfile
    from campus_backend.questionnaire.persistence.repository import SQLAlchemyQuestionnaireStore
    from campus_backend.questionnaire.schemas import QuestionnaireUpdate
    from campus_backend.questionnaire.service import save_questionnaire
    auth = account(client)
    payload = body(signature='保留')
    assert save(client, auth, payload).status_code == 200
    user_id = auth['user']['id']
    db.delete(db.get(StudentProfile, user_id))
    db.commit()
    with pytest.raises(AppError) as failure:
        save_questionnaire(SQLAlchemyQuestionnaireStore(db), load_questionnaire_catalog(), user_id,
                           QuestionnaireUpdate(**payload), 'questionnaire-save-0001')
    assert failure.value.code == 'profile_incomplete'


@pytest.mark.parametrize('field', ['school_id', 'college_id', 'major_id', 'grade'])
@pytest.mark.parametrize('payload', [body(signature='签名'), body(answers={'q2': ['q2_1']})])
def test_service_rejects_partial_legacy_profiles(client, db, monkeypatch, field, payload):
    from campus_backend.questionnaire.persistence.repository import _SQLAlchemyQuestionnaireTransaction
    auth = register_account(client)
    profile = {'school_id': 'csu', 'college_id': 'college', 'major_id': 'major', 'grade': 2}
    profile[field] = None
    # Current SQL constraints prevent partial rows; characterize a legacy/import adapter.
    monkeypatch.setattr(_SQLAlchemyQuestionnaireTransaction, 'get_profile', lambda self, user_id: profile)
    result = save(client, auth, payload)
    assert result.status_code == 422
    assert result.json()['error']['code'] == 'profile_incomplete'
    assert client.get(PATH).json()['version'] == 0
