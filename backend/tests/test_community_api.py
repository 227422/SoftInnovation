"""Student-facing community contracts through the real HTTP and persistence layers."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from campus_backend.profile.models import StudentProfile
from test_notice_v2_api import notice
from test_profile import account
from test_questionnaire import body as questionnaire_body, save as save_questionnaire
from test_subscriptions import NOW


POSTS = "/v2/community/posts"
COMMENTS = "/v2/community/comments"
REPORTS = "/v2/community/reports"
USERS = "/v2/community/users"
PROFILE = "/v2/me/public-profile"
POST_BODY = {"body": "校内交流", "topic_tags": ["competition"]}
AVATARS = [f"campus_{number:02}" for number in range(1, 13)]
AUTHOR_FIELDS = {"author_id", "nickname", "avatar_key", "grade", "education_stage", "region_name"}


def read(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def error(response, status, code=None):
    assert response.status_code == status, response.text
    if code:
        assert response.json()["error"]["code"] == code


def headers(auth, key=None):
    result = {"X-CSRF-Token": auth["csrf_token"]}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def student(client, email="community-author@example.com"):
    auth = account(client, email)
    read(client.patch("/v1/me/profile", headers=headers(auth, "community-academic-profile"), json={
        "school_id": "csu", "college_id": "csu-college-70de3a80ef24d4d4",
        "major_id": "csu-college-70de3a80ef24d4d4-080901-59318b4c25", "grade": 2,
        "education_stage": "undergraduate", "region_id": "430100", "expected_version": 0,
    }))
    return auth


def post(client, auth, *, key=None, **values):
    return read(client.post(POSTS, headers=headers(auth, key or str(uuid4())), json=POST_BODY | values), 201)


def comment(client, auth, post_id, body, **values):
    return read(client.post(f"{POSTS}/{post_id}/comments", headers=headers(auth, str(uuid4())),
                            json={"body": body, **values}), 201)


def ids(response, field="post_id"):
    return [item[field] for item in read(response)["items"]]


def test_posts_require_authentication_and_allow_browsing_without_academic_profile(client):
    assert client.get(POSTS).status_code == 401
    account(client)
    response = client.get(POSTS)
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [], "next_cursor": None}


@pytest.mark.parametrize("path", [POSTS + "/{id}", POSTS + "/{id}/comments", USERS + "/{id}"])
def test_community_detail_reads_require_authentication(client, path):
    error(client.get(path.format(id=uuid4())), 401)


def test_profile_allows_partial_updates_and_exact_unicode_whitespace(client):
    assert client.get(PROFILE).status_code == 401
    auth = account(client)
    assert read(client.get(PROFILE)) == {"nickname": None, "avatar_key": None, "available_avatar_keys": AVATARS}
    nickname = "𠀀" * 24
    assert read(client.patch(PROFILE, headers=headers(auth), json={
        "nickname": f"\u0085\u2007{nickname}\u2028\u3000", "avatar_key": "campus_12",
    })) == {"nickname": nickname, "avatar_key": "campus_12", "available_avatar_keys": AVATARS}
    for invalid in [{"nickname": "𠀀" * 25}, {"avatar_key": "campus_13"}, {"expected_version": 0}]:
        error(client.patch(PROFILE, headers=headers(auth), json=invalid), 422)
    assert read(client.get(PROFILE))["nickname"] == nickname
    assert read(client.patch(PROFILE, headers=headers(auth), json={"nickname": "\u202f\u3000"})) == {
        "nickname": None, "avatar_key": "campus_12", "available_avatar_keys": AVATARS,
    }
    assert read(client.patch(PROFILE, headers=headers(auth), json={"nickname": "\x1c"}))["nickname"] == "\x1c"
    assert read(client.patch(PROFILE, headers=headers(auth), json={"avatar_key": None}))["nickname"] == "\x1c"
    assert read(client.patch(PROFILE, headers=headers(auth), json={"nickname": None}))["avatar_key"] is None


def test_author_cards_reuse_public_fields_without_private_identity(app, client):
    auth = student(client)
    user_id = auth["user"]["id"]
    read(save_questionnaire(client, auth, questionnaire_body(signature="给个人主页看的签名")))
    created = post(client, auth, body="\u3000校内交流　")
    post_id = created["post_id"]
    assert created["author"] == {
        "author_id": user_id, "nickname": "校园同学", "avatar_key": None, "grade": 2,
        "education_stage": "undergraduate", "region_name": "湖南长沙",
    }
    assert created["body"] == "校内交流"
    assert created["status"] == "visible"
    assert created["version"] == 1
    assert (created["liked"], created["bookmarked"]) == (False, False)
    assert (created["like_count"], created["bookmark_count"], created["comment_count"]) == (0, 0, 0)
    assert created["post_type"] is None
    read(client.patch(PROFILE, headers=headers(auth), json={"nickname": "校友", "avatar_key": "campus_01"}))
    added = comment(client, auth, post_id, "想一起交流")
    with TestClient(app) as viewer:
        account(viewer, "community-viewer@example.com")
        detail = read(viewer.get(f"{POSTS}/{post_id}"))
        card = read(viewer.get(POSTS))["items"][0]
        homepage = read(viewer.get(f"{USERS}/{user_id}"))
        for value in (detail, card, added):
            assert set(value["author"]) == AUTHOR_FIELDS
            assert value["author"]["nickname"] == "校友"
            assert value["author"]["avatar_key"] == "campus_01"
            assert not {"author_id", "nickname", "signature", "email"} & value.keys()
            assert auth["user"]["email"] not in str(value)
        assert card["preview_comments"] == [{
            "comment_id": added["comment_id"], "author_id": user_id, "nickname": "校友",
            "body": "想一起交流", "created_at": added["created_at"],
        }]
        assert homepage == detail["author"] | {
            "signature": "给个人主页看的签名", "post_count": 1, "follower_count": 0,
            "following_count": 0, "is_following": False, "is_self": False,
        }
    assert read(client.get(f"{USERS}/{user_id}"))["is_self"] is True


@pytest.mark.parametrize("method,path,payload", [
    ("PATCH", PROFILE, {"nickname": "校友"}),
    ("POST", POSTS, POST_BODY),
    ("PATCH", POSTS + "/{id}", {"body": "新正文", "expected_version": 1}),
    ("DELETE", POSTS + "/{id}", None),
    ("POST", POSTS + "/{id}/comments", {"body": "评论"}),
    ("DELETE", COMMENTS + "/{id}", None),
    ("PUT", POSTS + "/{id}/like", {"liked": True}),
    ("PUT", POSTS + "/{id}/bookmark", {"bookmarked": True}),
    ("PUT", USERS + "/{id}/follow", {"following": True}),
    ("POST", REPORTS, {"target_type": "post", "target_id": "b5f68b7f-8005-4f47-9675-1915315c2baf",
                       "reason": "请检查这条内容"}),
])
def test_community_mutations_require_authentication_and_csrf(client, method, path, payload):
    path = path.format(id=uuid4())
    options = {"headers": {"Idempotency-Key": "community-csrf-test"}}
    if payload is not None:
        options["json"] = payload
    error(client.request(method, path, **options), 401)
    account(client)
    error(client.request(method, path, **options), 403)


def test_publish_gate_applies_before_post_and_comment_replay(client, db):
    auth = student(client)
    user_id = auth["user"]["id"]
    payload = {"body": "参与讨论"}
    post_headers = headers(auth, "community-post-replay")
    comment_headers = headers(auth, "community-comment-replay")
    created = read(client.post(POSTS, headers=post_headers, json=POST_BODY), 201)
    comments = f"{POSTS}/{created['post_id']}/comments"
    read(client.post(comments, headers=comment_headers, json=payload), 201)
    db.delete(db.get(StudentProfile, user_id))
    db.commit()
    for path, original_headers, body in [(POSTS, post_headers, POST_BODY), (comments, comment_headers, payload)]:
        error(client.post(path, headers=original_headers, json=body), 422, "profile_incomplete")
        error(client.post(path, headers=headers(auth, "community-new-key"), json=body), 422, "profile_incomplete")
    assert len(read(client.get(comments))["items"]) == 1


@pytest.mark.parametrize("key", [None, "k" * 7, "k" * 129])
def test_creation_rejects_missing_or_invalid_length_idempotency_keys(client, key):
    auth = student(client)
    post_id = post(client, auth)["post_id"]
    for path, payload in [
        (POSTS, POST_BODY), (f"{POSTS}/{post_id}/comments", {"body": "回复"}),
        (REPORTS, {"target_type": "post", "target_id": post_id, "reason": "请检查这条内容"}),
    ]:
        error(client.post(path, headers=headers(auth, key), json=payload), 422)


def test_idempotency_preserves_resource_identity_and_rejects_changed_payload(client):
    auth = student(client)
    post_headers = headers(auth, "k" * 8)
    first_post = read(client.post(POSTS, headers=post_headers, json=POST_BODY), 201)
    assert read(client.post(POSTS, headers=post_headers, json=POST_BODY), 201)["post_id"] == first_post["post_id"]
    error(client.post(POSTS, headers=post_headers, json=POST_BODY | {"body": "其他内容"}), 409, "key_payload_conflict")
    path = f"{POSTS}/{first_post['post_id']}/comments"
    comment_headers = headers(auth, "k" * 128)
    first_comment = read(client.post(path, headers=comment_headers, json={"body": "跟帖"}), 201)
    assert read(client.post(path, headers=comment_headers, json={"body": "跟帖"}), 201)["comment_id"] == first_comment["comment_id"]
    error(client.post(path, headers=comment_headers, json={"body": "其他评论"}), 409, "key_payload_conflict")
    assert ids(client.get(POSTS)) == [first_post["post_id"]]
    assert ids(client.get(path), "comment_id") == [first_comment["comment_id"]]


def test_post_edit_is_owned_and_versioned_and_withdrawal_hides_it(app, client):
    author = student(client)
    post_id = post(client, author)["post_id"]
    path = f"{POSTS}/{post_id}"
    changes = {"body": "  更新后的内容　", "topic_tags": ["course"], "post_type": "help", "expected_version": 1}
    with TestClient(app) as viewer:
        other = account(viewer, "community-other@example.com")
        error(viewer.patch(path, headers=headers(other), json=changes), 403)
        error(viewer.delete(path, headers=headers(other)), 403)
        saved = read(client.patch(path, headers=headers(author), json=changes))
        assert saved["version"] == 2
        assert saved["body"] == "更新后的内容"
        assert saved["topic_tags"] == ["course"]
        assert saved["post_type"] == "help"
        error(client.patch(path, headers=headers(author), json={**changes, "body": "过时编辑"}), 409, "version_conflict")
        assert read(viewer.get(path)) == saved
        assert client.delete(path, headers=headers(author)).status_code == 204
        error(viewer.get(path), 404)
        assert ids(viewer.get(POSTS)) == []


@pytest.mark.parametrize("invalid", [
    {"body": "　 "}, {"body": "𠀀" * 2001}, {"topic_tags": []}, {"topic_tags": ["not_a_topic"]},
    {"topic_tags": ["competition", "course", "employment", "research"]}, {"post_type": "discussion"},
    {"author_id": "injected"}, {"notice_id": ""}, {"contest_id": "C00"},
])
def test_invalid_post_payload_has_no_write(client, invalid):
    auth = student(client)
    error(client.post(POSTS, headers=headers(auth, "bad-post-data"), json=POST_BODY | invalid), 422)
    assert ids(client.get(POSTS)) == []


def test_post_body_accepts_2000_codepoints_and_deduplicates_topic_ids(client):
    auth = student(client)
    created = post(client, auth, body=f"　{'𠀀' * 2000} ", topic_tags=["course", "course", "competition"])
    assert created["body"] == "𠀀" * 2000
    assert created["topic_tags"] == ["course", "competition"]


def test_post_references_use_student_visibility_and_known_contests(app, client):
    auth = student(client)
    notice(app, "eligible-notice")
    notice(app, "removed-notice", admission="excluded", category=None)
    notice(app, "other-school-notice", audience=[{
        "school_id": "other", "college_ids": [], "major_ids": [], "grades": [], "admission_years": [],
    }])
    for invalid in ("removed-notice", "missing-notice", "other-school-notice"):
        error(client.post(POSTS, headers=headers(auth, "missing-notice-key"),
                          json=POST_BODY | {"notice_id": invalid}), 404)
    created = post(client, auth, notice_id="eligible-notice", contest_id="C01")
    assert (created["notice_id"], created["contest_id"]) == ("eligible-notice", "C01")
    error(client.patch(f"{POSTS}/{created['post_id']}", headers=headers(auth),
                       json={"notice_id": None, "expected_version": 1}), 422)


def test_recommendations_use_explicit_preferences_and_q2_is_independent(app, client):
    app.state.clock = lambda: NOW
    auth = student(client)
    same_rank = [post(client, auth, post_type="answer") for _ in range(2)]
    app.state.clock = lambda: NOW + timedelta(seconds=1)
    new_answer = post(client, auth, post_type="answer")
    other_topic = post(client, auth, post_type="answer", topic_tags=["course"])
    help_post = post(client, auth, post_type="help")
    newest = [new_answer, other_topic, help_post]
    latest = sorted(item["post_id"] for item in newest) + sorted(item["post_id"] for item in same_rank)
    assert ids(client.get(POSTS)) == latest
    read(save_questionnaire(client, auth, questionnaire_body(answers={"q1": ["q1_1"], "q4": ["q4_2"]})))
    recommended = [new_answer["post_id"], *sorted(item["post_id"] for item in same_rank),
                   other_topic["post_id"], help_post["post_id"]]
    assert ids(client.get(POSTS)) == recommended
    assert ids(client.get(POSTS, params={"sort": "latest"})) == latest
    first = read(client.get(POSTS, params={"limit": 1}))
    read(save_questionnaire(client, auth, questionnaire_body(answers={"q2": ["q2_1"]}, expected_version=1),
                            key="community-q2-change"))
    assert ids(client.get(POSTS, params={"cursor": first["next_cursor"]})) == recommended[1:]
    assert ids(client.get(POSTS)) == recommended
    read(save_questionnaire(client, auth, questionnaire_body(answers={"q1": []}, expected_version=2),
                            key="community-q1-change"))
    error(client.get(POSTS, params={"cursor": first["next_cursor"]}), 409, "list_changed")


def test_combined_post_filters_apply_before_pagination_and_search_is_literal(app, client):
    app.state.clock = lambda: NOW
    notice(app, "eligible-notice")
    author = student(client)
    author_id = author["user"]["id"]
    base = {"body": "进度 100% 交流", "post_type": "answer", "notice_id": "eligible-notice", "contest_id": "C01"}
    wanted = post(client, author, **base)
    app.state.clock = lambda: NOW + timedelta(seconds=1)
    misses = [post(client, author, **(base | change)) for change in [
        {"body": "进度 1000 交流"}, {"post_type": "help"}, {"notice_id": None},
        {"contest_id": None}, {"topic_tags": ["course"]},
    ]]
    unbookmarked = post(client, author, **base)
    with TestClient(app) as reader:
        viewer = student(reader, "community-interaction-viewer@example.com")
        wrong_author = post(reader, viewer, **base)
        for item in [wanted, *misses, wrong_author]:
            read(reader.put(f"{POSTS}/{item['post_id']}/bookmark", headers=headers(viewer), json={"bookmarked": True}))
        path = f"{USERS}/{author_id}/follow"
        read(reader.put(path, headers=headers(viewer), json={"following": True}))
        criteria = {"sort": "latest", "topic_tag": "competition", "post_type": "answer",
                    "notice_id": "eligible-notice", "contest_id": "C01", "author_id": author_id,
                    "following_only": "true", "bookmarked_only": "true", "q": "　100%  ", "limit": 1}
        result = read(reader.get(POSTS, params=criteria))
        assert [row["post_id"] for row in result["items"]] == [wanted["post_id"]]
        assert result["next_cursor"] is None
        assert ids(reader.get(POSTS, params=criteria | {"bookmarked_only": "false"})) == [unbookmarked["post_id"]]
        read(reader.put(path, headers=headers(viewer), json={"following": False}))
        assert ids(reader.get(POSTS, params=criteria)) == []


@pytest.mark.parametrize("params", [
    {"sort": "popular"}, {"topic_tag": "unknown"}, {"post_type": "discussion"}, {"q": "𠀀" * 51},
    {"limit": 0}, {"limit": 51},
])
def test_invalid_post_filters_are_rejected(client, params):
    account(client)
    error(client.get(POSTS, params=params), 422)


def test_post_cursor_binds_query_and_account_and_excludes_new_rows(app, client):
    app.state.clock = lambda: NOW
    auth = student(client)
    prior = sorted(post(client, auth)["post_id"] for _ in range(4))
    first = read(client.get(POSTS, params={"sort": "latest", "limit": 1}))
    assert [item["post_id"] for item in first["items"]] == prior[:1]
    cursor = first["next_cursor"]
    assert cursor
    for change in [{"sort": "recommended"}, {"topic_tag": "competition"}, {"post_type": "answer"},
                   {"notice_id": "valid-notice"}, {"contest_id": "C01"}, {"following_only": "true"},
                   {"bookmarked_only": "true"}, {"author_id": auth["user"]["id"]}, {"q": "交流"}]:
        error(client.get(POSTS, params={"cursor": cursor, "sort": "latest", **change}), 409, "list_changed")
    for invalid in ("invalid-cursor", ("a" if cursor[0] != "a" else "b") + cursor[1:]):
        error(client.get(POSTS, params={"cursor": invalid, "sort": "latest"}), 422, "invalid_cursor")
    with TestClient(app) as other:
        account(other, "community-cursor-other@example.com")
        error(other.get(POSTS, params={"cursor": cursor, "sort": "latest"}), 409, "list_changed")
    app.state.clock = lambda: NOW - timedelta(seconds=1)
    newcomer = post(client, auth)["post_id"]
    assert client.delete(f"{POSTS}/{prior[1]}", headers=headers(auth)).status_code == 204
    assert ids(client.get(POSTS, params={"cursor": cursor, "sort": "latest"})) == prior[2:]
    assert ids(client.get(POSTS, params={"sort": "latest"})) == [prior[0], *prior[2:], newcomer]


def test_comments_are_flat_and_previews_hide_removed_reply_authors(app, client):
    app.state.clock = lambda: NOW
    auth = student(client)
    post_id = post(client, auth)["post_id"]
    comment_path = f"{POSTS}/{post_id}/comments"
    original = comment(client, auth, post_id, "第一条评论")
    original_id = original["comment_id"]
    with TestClient(app) as other:
        other_auth = student(other, "community-commenter@example.com")
        read(other.patch(PROFILE, headers=headers(other_auth), json={"nickname": "匿名读者"}))
        app.state.clock = lambda: NOW + timedelta(seconds=1)
        reply_payload = {"body": "　回复第一条 ", "reply_to_comment_id": original_id}
        reply_headers = headers(other_auth, "community-reply-original")
        reply = read(other.post(comment_path, headers=reply_headers, json=reply_payload), 201)
        second = comment(other, other_auth, post_id, "同一时刻新增")
        reply_id = reply["comment_id"]
        assert reply["body"] == "回复第一条"
        assert reply["post_id"] == post_id
        assert reply["reply_to_comment_id"] == original_id
        assert reply["reply_to_nickname"] == "校园同学"
        assert not {"replies", "reply_to", "children"} & reply.keys()
        recent = sorted([reply_id, second["comment_id"]])
        assert ids(other.get(comment_path), "comment_id") == [original_id, *recent]
        card = read(other.get(POSTS))["items"][0]
        assert card["comment_count"] == 3
        assert [item["comment_id"] for item in card["preview_comments"]] == recent
        error(other.delete(f"{COMMENTS}/{original_id}", headers=headers(other_auth)), 403)
        assert client.delete(f"{COMMENTS}/{original_id}", headers=headers(auth)).status_code == 204
        listed = read(other.get(comment_path))["items"]
        assert [item["comment_id"] for item in listed] == recent
        surviving_reply = next(item for item in listed if item["comment_id"] == reply_id)
        assert surviving_reply["reply_to_comment_id"] == original_id
        assert surviving_reply["reply_to_nickname"] is None
        replay = read(other.post(comment_path, headers=reply_headers, json=reply_payload), 201)
        assert replay["comment_id"] == reply_id
        assert replay["reply_to_nickname"] is None
        assert read(other.get(f"{POSTS}/{post_id}"))["comment_count"] == 2
        assert other.delete(f"{COMMENTS}/{second['comment_id']}", headers=headers(other_auth)).status_code == 204
        card = read(other.get(POSTS))["items"][0]
        assert card["comment_count"] == 1
        assert [item["comment_id"] for item in card["preview_comments"]] == [reply_id]
        error(other.post(comment_path, headers=headers(other_auth, "reply-to-removed"),
                         json={"body": "再回复", "reply_to_comment_id": original_id}), 404)


def test_comment_validates_codepoints_and_rejects_cross_post_replies(client):
    auth = student(client)
    first, second = [post(client, auth)["post_id"] for _ in range(2)]
    long_body = "𠀀" * 500
    foreign = comment(client, auth, first, f"　{long_body}　")
    assert foreign["body"] == long_body
    path = f"{POSTS}/{second}/comments"
    for invalid in ({"body": " 　"}, {"body": "𠀀" * 501}, {"body": "评论", "replies": []}):
        error(client.post(path, headers=headers(auth, "invalid-comment"), json=invalid), 422)
    error(client.post(path, headers=headers(auth, "cross-post-reply"),
                      json={"body": "串帖", "reply_to_comment_id": foreign["comment_id"]}), 404)
    assert ids(client.get(path), "comment_id") == []


def test_comment_cursor_binds_parent_and_account_and_excludes_new_rows(app, client):
    app.state.clock = lambda: NOW
    auth = student(client)
    post_id, other_post_id = [post(client, auth)["post_id"] for _ in range(2)]
    prior = sorted(comment(client, auth, post_id, f"留言 {index}")["comment_id"] for index in range(4))
    path = f"{POSTS}/{post_id}/comments"
    first = read(client.get(path, params={"limit": 1}))
    assert [item["comment_id"] for item in first["items"]] == prior[:1]
    cursor = first["next_cursor"]
    assert cursor
    error(client.get(f"{POSTS}/{other_post_id}/comments", params={"cursor": cursor}), 409, "list_changed")
    error(client.get(path, params={"cursor": "invalid-cursor"}), 422, "invalid_cursor")
    error(client.get(path, params={"limit": 51}), 422)
    with TestClient(app) as other:
        account(other, "community-comment-cursor-other@example.com")
        error(other.get(path, params={"cursor": cursor}), 409, "list_changed")
    app.state.clock = lambda: NOW + timedelta(seconds=1)
    added = comment(client, auth, post_id, "分页开始之后")["comment_id"]
    assert client.delete(f"{COMMENTS}/{prior[1]}", headers=headers(auth)).status_code == 204
    assert ids(client.get(path, params={"cursor": cursor}), "comment_id") == prior[2:]
    assert ids(client.get(path), "comment_id") == [prior[0], *prior[2:], added]


@pytest.mark.parametrize("action,field,count", [
    ("like", "liked", "like_count"), ("bookmark", "bookmarked", "bookmark_count"),
])
def test_post_interactions_are_viewer_owned_idempotent_state(app, client, action, field, count):
    author = student(client)
    post_id = post(client, author)["post_id"]
    path = f"{POSTS}/{post_id}"
    with TestClient(app) as other:
        viewer = account(other, "community-interacting-viewer@example.com")
        for value in (True, True, False, False):
            actual = read(other.put(f"{path}/{action}", headers=headers(viewer), json={field: value}))
            assert actual == {"post_id": post_id, field: value, count: int(value)}
            assert read(other.get(path))[field] is value
            owner_view = read(client.get(path))
            assert owner_view[field] is False
            assert owner_view[count] == int(value)
        error(other.put(f"{path}/{action}", headers=headers(viewer), json={field: "true"}), 422)


def test_follow_is_idempotent_and_updates_both_homepage_counts(app, client):
    viewer = account(client)
    viewer_id = viewer["user"]["id"]
    with TestClient(app) as target_client:
        target = account(target_client, "community-follow-target@example.com")
        target_id = target["user"]["id"]
        target_path = f"{USERS}/{target_id}"
        assert read(client.get(target_path))["grade"] is None
        for state in (True, True, False, False):
            result = read(client.put(f"{target_path}/follow", headers=headers(viewer), json={"following": state}))
            assert result == {"user_id": target_id, "following": state, "follower_count": int(state)}
            assert read(client.get(target_path))["is_following"] is state
            assert read(client.get(f"{USERS}/{viewer_id}"))["following_count"] == int(state)
            assert read(target_client.get(target_path))["follower_count"] == int(state)
        error(client.put(f"{USERS}/{viewer_id}/follow", headers=headers(viewer), json={"following": True}), 422)
        missing = f"{USERS}/{uuid4()}"
        error(client.get(missing), 404)
        error(client.put(f"{missing}/follow", headers=headers(viewer), json={"following": True}), 404)


def test_report_deduplicates_open_target_and_rejects_conflicting_key(app, client):
    author = student(client)
    post_id = post(client, author)["post_id"]
    with TestClient(app) as other:
        viewer = account(other, "community-reporter@example.com")
        payload = {"target_type": "post", "target_id": post_id, "reason": "　请核实这条内容　"}
        first_key = headers(viewer, "community-report-first")
        first = read(other.post(REPORTS, headers=first_key, json=payload), 201)
        assert first["status"] == "open"
        assert read(other.post(REPORTS, headers=first_key, json=payload), 201) == first
        changed = payload | {"reason": "这是另一条原因"}
        error(other.post(REPORTS, headers=first_key, json=changed), 409, "key_payload_conflict")
        assert read(other.post(REPORTS, headers=headers(viewer, "community-report-second"), json=changed), 201) == first
        for invalid in ({"reason": "　太短　"}, {"reason": "𠀀" * 201}, {"target_type": "user"}, {"status": "resolved"}):
            error(other.post(REPORTS, headers=headers(viewer, "community-report-invalid"), json=payload | invalid), 422)
        error(other.post(REPORTS, headers=headers(viewer, "community-report-missing"),
                         json=payload | {"target_id": str(uuid4())}), 404)


def moderate(app, report_id, action, *, expected_version=1, reason='本次审核处理'):
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore
    from campus_backend.community.service import CommunityService

    with app.state.session_factory() as db:
        service = CommunityService(SQLAlchemyCommunityStore(db), clock=app.state.clock)
        return service.moderate_report(report_id, action=action, moderator_id="maintainer", reason=reason,
                                       expected_version=expected_version)


def test_keep_resolves_a_report_and_preserves_visibility(app, client):
    auth = student(client)
    post_id = post(client, auth)["post_id"]
    payload = {"target_type": "post", "target_id": post_id, "reason": "请检查该条内容"}
    first = read(client.post(REPORTS, headers=headers(auth, "moderate-keep-first"), json=payload), 201)
    resolution = moderate(app, first["report_id"], "keep")
    assert (resolution["status"], resolution["action"], resolution["moderator_id"]) == ("resolved", "keep", "maintainer")
    assert read(client.get(f"{POSTS}/{post_id}"))["status"] == "visible"
    second = read(client.post(REPORTS, headers=headers(auth, "moderate-keep-second"), json=payload), 201)
    assert second["status"] == "open"
    assert second["report_id"] != first["report_id"]


def test_moderation_hides_comments_and_removes_post_from_every_public_entrypoint(app, client):
    auth = student(client)
    post_id = post(client, auth)["post_id"]
    parent_path = f"{POSTS}/{post_id}"
    comment_path = f"{parent_path}/comments"
    first = comment(client, auth, post_id, "第一条评论")["comment_id"]
    second = comment(client, auth, post_id, "第二条评论", reply_to_comment_id=first)["comment_id"]
    with TestClient(app) as other:
        viewer = student(other, "community-moderation-viewer@example.com")
        for kind, target in (("comment", first), ("post", post_id)):
            report = read(other.post(REPORTS, headers=headers(viewer, f"moderate-{kind}"),
                                     json={"target_type": kind, "target_id": target, "reason": "请检查该条内容"}), 201)
            moderate(app, report["report_id"], "remove")
            if kind == "comment":
                assert ids(other.get(comment_path), "comment_id") == [second]
                remaining = read(other.get(comment_path))["items"][0]
                assert remaining["reply_to_nickname"] is None
                card = read(other.get(POSTS))["items"][0]
                assert card["comment_count"] == 1
                assert [item["comment_id"] for item in card["preview_comments"]] == [second]

        assert ids(other.get(POSTS)) == []
        error(other.get(parent_path), 404)
        error(other.get(comment_path), 404)
        error(other.put(f"{parent_path}/like", headers=headers(viewer), json={"liked": True}), 404)
        error(other.put(f"{parent_path}/bookmark", headers=headers(viewer), json={"bookmarked": True}), 404)
        error(other.post(comment_path, headers=headers(viewer, "reply-to-hidden-parent"),
                         json={"body": "回应不可见评论", "reply_to_comment_id": second}), 404)
        error(other.post(REPORTS, headers=headers(viewer, "report-hidden-child"),
                         json={"target_type": "comment", "target_id": second, "reason": "请检查不可见的评论"}), 404)
        assert read(other.get(f"{USERS}/{auth['user']['id']}"))["post_count"] == 0


def test_default_and_maximum_page_sizes_and_pending_visibility(app, client):
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore

    auth = student(client)
    user_id = auth["user"]["id"]
    parent = post(client, auth)["post_id"]
    pending_post, pending_comment = str(uuid4()), str(uuid4())
    with app.state.session_factory() as db:
        with SQLAlchemyCommunityStore(db).transaction() as store:
            for index in range(51):
                store.add_post({"post_id": str(uuid4()), "author_id": user_id, **POST_BODY,
                                "status": "visible", "created_at": NOW.timestamp(), "version": 1})
                store.add_comment({"comment_id": str(uuid4()), "post_id": parent, "author_id": user_id,
                                   "body": f"补充留言 {index}", "status": "visible", "created_at": NOW.timestamp()})
            store.add_post({"post_id": pending_post, "author_id": user_id, **POST_BODY,
                            "status": "pending", "created_at": NOW.timestamp() + 2, "version": 1})
            store.add_comment({"comment_id": pending_comment, "post_id": parent, "author_id": user_id,
                               "body": "待审留言", "status": "pending", "created_at": NOW.timestamp() + 2})
    for path, default in [(POSTS, 20), (f"{POSTS}/{parent}/comments", 10)]:
        first = read(client.get(path))
        assert len(first["items"]) == default
        assert first["next_cursor"]
        largest = read(client.get(path, params={"limit": 50}))
        assert len(largest["items"]) == 50
        assert largest["next_cursor"]
    card = next(item for item in read(client.get(POSTS))["items"] if item["post_id"] == parent)
    assert card["comment_count"] == 51
    assert len(card["preview_comments"]) == 2
    assert pending_comment not in {item["comment_id"] for item in card["preview_comments"]}
    error(client.get(f"{POSTS}/{pending_post}"), 404)
    error(client.get(f"{POSTS}/{pending_post}/comments"), 404)
