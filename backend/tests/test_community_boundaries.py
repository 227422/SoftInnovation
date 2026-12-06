"""Reviewed integration boundaries: hidden existence, cursors and browser sessions."""
import pytest
from fastapi.testclient import TestClient

from campus_backend.community.cursor import CommunityCursor
from test_community_api import POSTS, PROFILE, USERS, student, headers, post, comment, read, error
from test_profile import account


def test_cursor_size_does_not_grow_with_feed_size():
    codec = CommunityCursor(b'cursor-size-test')
    rows = [{'sequence': index} for index in range(1, 2001)]
    _, cursor = codec.page(rows, 'a' * 64, 1)
    assert len(cursor) < 1024


@pytest.mark.parametrize('target', ['post', 'comment'])
def test_non_author_cannot_distinguish_withdrawn_resource(app, client, target):
    auth = student(client)
    parent = post(client, auth)['post_id']
    path = f'{POSTS}/{parent}' if target == 'post' else '/v2/community/comments/' + comment(client, auth, parent, '评论')['comment_id']
    assert client.delete(path, headers=headers(auth)).status_code == 204
    assert client.delete(path, headers=headers(auth)).status_code == 204
    with TestClient(app) as other:
        viewer = account(other, 'hidden-viewer@example.com')
        error(other.delete(path, headers=headers(viewer)), 404)


def test_public_nickname_matches_module_one_projection(client, db):
    from campus_backend.questionnaire.service import public_author
    from campus_backend.questionnaire.persistence.repository import SQLAlchemyQuestionnaireStore
    auth = student(client)
    read(client.patch(PROFILE, headers=headers(auth), json={'nickname': '\x1c'}))
    projected = public_author(SQLAlchemyQuestionnaireStore(db), auth['user']['id'])
    assert projected['nickname'] == '\x1c'


@pytest.mark.parametrize('method', ['PUT', 'DELETE'])
def test_allowed_browser_origin_can_preflight_community_mutations(client, method):
    response = client.options(POSTS + '/some-post' + ('/like' if method == 'PUT' else ''), headers={
        'Origin': 'http://localhost:8000', 'Access-Control-Request-Method': method,
        'Access-Control-Request-Headers': 'Content-Type,X-CSRF-Token',
    })
    assert response.status_code == 200, response.text
    assert method in response.headers['access-control-allow-methods']
    blocked = client.options(POSTS + '/some-post', headers={
        'Origin': 'https://untrusted.example.test', 'Access-Control-Request-Method': method,
    })
    assert blocked.status_code == 400


def test_account_specific_community_reads_are_never_cacheable(client):
    auth = student(client)
    for path in (PROFILE, POSTS, f"{USERS}/{auth['user']['id']}"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers.get('cache-control') == 'no-store'


def test_edits_reset_only_active_ranking_or_filter_groups(app, client):
    from test_community_api import save_questionnaire, questionnaire_body
    auth = student(client)
    read(save_questionnaire(client, auth, questionnaire_body(answers={'q1': ['q1_1']})))
    first_post = post(client, auth, post_type='answer')
    second = post(client, auth, post_type='help')
    first = read(client.get(POSTS, params={'limit': 1}))
    cursor = first['next_cursor']
    assert first['items'][0]['post_id'] == first_post['post_id']
    # Editing within the same matching group keeps a valid cursor.
    read(client.patch(f"{POSTS}/{second['post_id']}", headers=headers(auth),
                      json={'body': '同组正文更新', 'expected_version': 1}))
    assert len(read(client.get(POSTS, params={'cursor': cursor}))['items']) == 1
    # Moving a post to the preferred group must not silently repeat or skip it.
    read(client.patch(f"{POSTS}/{second['post_id']}", headers=headers(auth),
                      json={'post_type': 'answer', 'expected_version': 2}))
    error(client.get(POSTS, params={'cursor': cursor}), 409, 'list_changed')
    fresh = read(client.get(POSTS, params={'limit': 1}))
    last = next(p for p in (first_post['post_id'], second['post_id']) if p != fresh['items'][0]['post_id'])
    assert client.delete(f'{POSTS}/{last}', headers=headers(auth)).status_code == 204
    assert read(client.get(POSTS, params={'cursor': fresh['next_cursor']})) == {'items': [], 'next_cursor': None}


def test_simultaneous_post_replay_and_versioned_updates_are_atomic(client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    auth = student(client)
    barrier = Barrier(2)

    def create():
        barrier.wait(timeout=5)
        return client.post(POSTS, headers=headers(auth, 'parallel-create'),
                           json={'body': '并发提交一次', 'topic_tags': ['course']})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: create(), range(2)))
    assert [r.status_code for r in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()
    assert len(read(client.get(POSTS))['items']) == 1
    post_id = responses[0].json()['post_id']
    barrier = Barrier(2)

    def update(index):
        barrier.wait(timeout=5)
        return client.patch(f'{POSTS}/{post_id}', headers=headers(auth),
                            json={'body': f'并发编辑{index}', 'expected_version': 1})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(update, range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert read(client.get(f'{POSTS}/{post_id}'))['version'] == 2


def test_unrelated_author_and_nonmatching_intersection_edits_do_not_reset_cursor(app, client):
    auth = student(client)
    for _ in range(2):
        post(client, auth, body='考试讨论', post_type='answer')
    nonmatch = post(client, auth, body='课程问题', post_type='help')['post_id']
    filters = {'author_id': auth['user']['id'], 'q': '考试', 'post_type': 'answer', 'limit': 1}
    with TestClient(app) as other:
        other_auth = student(other, 'unrelated-author@example.com')
        other_id = post(other, other_auth, body='课程问题', post_type='answer')['post_id']
        first = read(client.get(POSTS, params=filters))
        read(other.patch(f'{POSTS}/{other_id}', headers=headers(other_auth),
                         json={'body': '考试讨论', 'expected_version': 1}))
        read(client.patch(f'{POSTS}/{nonmatch}', headers=headers(auth),
                          json={'body': '考试讨论', 'expected_version': 1}))
        second = read(client.get(POSTS, params=filters | {'cursor': first['next_cursor']}))
        assert len(second['items']) == 1
        assert second['items'][0]['post_id'] != first['items'][0]['post_id']
