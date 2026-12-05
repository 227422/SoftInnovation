"""Questionnaire contract: partial saves, validation, replay and projections."""
from itertools import combinations

import pytest

from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.projection import project
from test_profile import account as register_account

PATH = "/v2/me/questionnaire"
EMPTY_ANSWERS = {f"q{index}": [] for index in range(1, 8)}


def account(client):
    auth = register_account(client)
    response = client.patch('/v1/me/profile', json={
        'school_id': 'csu', 'college_id': 'csu-college-70de3a80ef24d4d4',
        'major_id': 'csu-college-70de3a80ef24d4d4-080901-59318b4c25', 'grade': 2, 'expected_version': 0,
    }, headers={'X-CSRF-Token': auth['csrf_token'], 'Idempotency-Key': 'questionnaire-profile'})
    assert response.status_code == 200, response.text
    return auth


def save(client, auth, payload, key="questionnaire-save-0001"):
    return client.patch(PATH, json=payload,
                        headers={"X-CSRF-Token": auth["csrf_token"], "Idempotency-Key": key})


def body(**overrides):
    payload = {"questionnaire_version": 1, "expected_version": 0}
    payload.update(overrides)
    return payload


def test_empty_questionnaire_returns_every_question(client):
    assert client.get(PATH).status_code == 401
    auth = account(client)
    response = client.get(PATH)
    assert response.status_code == 200, response.text
    assert response.json() == {"questionnaire_version": 1, "version": 0,
                               "answers": EMPTY_ANSWERS, "signature": None}
    assert auth["csrf_token"]


def test_first_save_keeps_answers_and_signature(client):
    auth = account(client)
    response = save(client, auth, body(answers={"q1": ["q1_1"], "q2": ["q2_1"], "q4": ["q4_2"]},
                                       signature="正在学编程"))
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["version"] == 1
    assert saved["answers"]["q1"] == ["q1_1"]
    assert saved["answers"]["q2"] == ["q2_1"]
    assert saved["answers"]["q4"] == ["q4_2"]
    assert saved["answers"]["q7"] == []
    assert saved["signature"] == "正在学编程"
    assert client.get(PATH).json() == saved


def test_omitted_questions_keep_their_answers_and_empty_list_clears(client):
    auth = account(client)
    save(client, auth, body(answers={"q2": ["q2_1", "q2_6"]}), key="questionnaire-first-01")
    only_signature = save(client, auth, {"questionnaire_version": 1, "expected_version": 1,
                                         "signature": "改个签名"}, key="questionnaire-second-01")
    assert only_signature.status_code == 200, only_signature.text
    assert only_signature.json()["answers"]["q2"] == ["q2_1", "q2_6"]
    cleared = save(client, auth, {"questionnaire_version": 1, "expected_version": 2,
                                  "answers": {"q2": []}}, key="questionnaire-third-01")
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["answers"]["q2"] == []


def test_signature_can_be_cleared_with_null(client):
    auth = account(client)
    save(client, auth, body(signature="一句签名"), key="questionnaire-sign-01")
    cleared = save(client, auth, {"questionnaire_version": 1, "expected_version": 1,
                                  "signature": None}, key="questionnaire-sign-02")
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["signature"] is None


@pytest.mark.parametrize("answers", [
    {"q9": ["q9_1"]},
    {"q2": ["q2_99"]},
    {"q2": ["q2_2"]},
    {"q2": ["q2_5"]},
    {"q2": ["q2_1", "q2_1"]},
    {"q1": ["q1_1", "q1_3"]},
    {"q2": ["q2_1", "q2_7"]},
    {"q4": ["q4_1", "q4_4"]},
])
def test_invalid_answers_reject_the_whole_submission(client, answers):
    auth = account(client)
    response = save(client, auth, body(answers=answers))
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
    assert client.get(PATH).json()["version"] == 0


def test_stale_catalog_version_is_rejected(client):
    auth = account(client)
    response = save(client, auth, {"questionnaire_version": 99, "expected_version": 0})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == "stale_catalog"


def test_version_conflict_and_idempotent_replay(client):
    auth = account(client)
    first = body(answers={"q2": ["q2_1"]})
    assert save(client, auth, first, key="questionnaire-key-aa").status_code == 200
    conflict = save(client, auth, body(answers={"q2": ["q2_6"]}), key="questionnaire-key-bb")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "version_conflict"

    replay = save(client, auth, first, key="questionnaire-key-aa")
    assert replay.status_code == 200
    assert replay.json()["answers"]["q2"] == ["q2_1"]
    reused = save(client, auth, body(answers={"q2": ["q2_3"]}, expected_version=1),
                  key="questionnaire-key-aa")
    assert reused.status_code == 409
    assert reused.json()["error"]["code"] == "key_payload_conflict"


def test_signature_never_reaches_recommendations():
    catalog = load_questionnaire_catalog()
    answers = {**EMPTY_ANSWERS, "q2": ["q2_1"], "q4": ["q4_2"], "q1": ["q1_1"]}
    identity = {"user_id": "u1", "school_id": "csu",
                "college_id": "csu-college-70de3a80ef24d4d4",
                "major_id": "csu-college-70de3a80ef24d4d4-080901-59318b4c25", "grade": 1}
    projection = project(catalog, answers, identity)
    assert projection["for_notices"]["notice_categories"] == ["competition"]
    assert projection["for_notices"]["competition_preferences"] == ["professional"]
    assert projection["for_community"]["topic_tags"] == ["competition"]
    assert projection["for_community"]["preferred_post_types"] == ["answer"]
    assert projection["for_notices"]["grade"] == 1


def test_later_answers_replace_the_first_guess_per_group():
    catalog = load_questionnaire_catalog()
    base = {**EMPTY_ANSWERS, "q3": ["q3_3"]}
    assert project(catalog, base, {})["for_community"]["topic_tags"] == ["course", "employment"]

    replaced = project(catalog, {**base, "q6": ["q6_2"]}, {})["for_community"]["topic_tags"]
    assert replaced == ["course", "postgrad_exam"]

    kept = project(catalog, {**base, "q6": []}, {})["for_community"]["topic_tags"]
    assert kept == ["course", "employment"]


def test_all_q2_subscriptions_leave_the_same_community_preferences(client):
    auth = account(client)
    identity = {"user_id": client.get("/v1/auth/session").json()["user"]["id"]}
    catalog = load_questionnaire_catalog()
    other_answers = {"q1": ["q1_1"], "q3": ["q3_3"], "q4": ["q4_2"],
                     "q5": ["q5_1"], "q6": ["q6_2", "q6_3"], "q7": ["q7_5"]}
    first = save(client, auth, body(answers=other_answers))
    assert first.status_code == 200, first.text
    saved = first.json()
    community = project(catalog, saved["answers"], identity)["for_community"]
    assert community["preferred_post_types"] == ["answer"]
    assert set(community["topic_tags"]) == {"competition", "research", "postgrad_exam", "study_abroad", "aid"}

    categories = {"q2_1": "competition", "q2_3": "further_study",
                  "q2_4": "employment", "q2_6": "daily"}
    selections = [selection for size in range(len(categories) + 1)
                  for selection in combinations(categories, size)]
    for index, selection in enumerate([*selections, ("q2_7",)]):
        result = save(client, auth, body(answers={"q2": list(selection)}, expected_version=saved["version"]),
                      key=f"questionnaire-combination-{index}")
        assert result.status_code == 200, result.text
        saved = result.json()
        assert saved["answers"]["q2"] == list(selection)
        output = project(catalog, saved["answers"], identity)
        assert output["for_community"] == community
        assert output["for_notices"]["notice_categories"] == [categories[key] for key in selection
                                                              if key in categories]
        assert output["for_notices"]["competition_preferences"] == ["professional"]


def test_subscribing_nothing_leaves_categories_empty():
    catalog = load_questionnaire_catalog()
    projection = project(catalog, {**EMPTY_ANSWERS, "q2": ["q2_7"], "q4": ["q4_2"]}, {})
    assert projection["for_notices"]["notice_categories"] == []
    # Q4 still feeds the competition topic lean in the community.
    assert projection["for_notices"]["competition_preferences"] == ["professional"]


def test_public_author_exposes_only_public_fields(client, db):
    from campus_backend.questionnaire.persistence.repository import SQLAlchemyQuestionnaireStore
    from campus_backend.questionnaire.service import public_author

    auth = account(client)
    save(client, auth, body(answers={"q2": ["q2_1"]}, signature="只想让你看到这句"),
         key="questionnaire-public-01")
    store = SQLAlchemyQuestionnaireStore(db)
    user_id = client.get("/v1/auth/session").json()["user"]["id"]
    card = public_author(store, user_id)
    assert card == {"author_id": user_id, "nickname": "校园同学", "signature": "只想让你看到这句"}
    assert public_author(store, "someone-without-questionnaire") == {
        "author_id": "someone-without-questionnaire", "nickname": "校园同学", "signature": None}


def test_catalog_is_the_single_source_and_matches_the_shared_material():
    import json
    from pathlib import Path
    from campus_backend.questionnaire.catalog import DATA

    root = Path(__file__).resolve().parents[2]
    catalog = json.loads(DATA.read_text(encoding='utf-8'))
    for file in ['docs/materials/问卷与社区标签.json', 'android/app/src/demo/assets/questionnaire/catalog.json']:
        assert json.loads((root / file).read_text(encoding='utf-8')) == catalog


def test_catalog_requires_a_session_and_returns_questions(client):
    assert client.get('/v1/catalog/questionnaire').status_code == 401
    account(client)
    payload = client.get('/v1/catalog/questionnaire').json()
    assert payload['version'] == 1
    assert [item['id'] for item in payload['questions']] == [f'q{index}' for index in range(1, 9)]
    assert payload['intro']['preamble'] == '由创作者自行输入'


def test_postgraduate_defaults_from_synced_catalog_and_specific_direction_override():
    catalog = load_questionnaire_catalog()
    answers = {**EMPTY_ANSWERS, 'q3': ['q3_1', 'q3_5']}
    assert project(catalog, answers, {})['for_community']['topic_tags'] == [
        'postgrad_recommendation', 'postgrad_exam', 'study_abroad']
    assert project(catalog, {**answers, 'q6': ['q6_2']}, {})['for_community']['topic_tags'] == ['postgrad_exam']
    assert project(catalog, {**EMPTY_ANSWERS, 'q3': ['q3_2'], 'q5': ['q5_3']}, {})['for_community']['topic_tags'] == []
