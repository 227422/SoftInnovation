"""Reviewed integration boundaries: hidden existence, cursors and browser sessions."""
import pytest
from fastapi.testclient import TestClient

from campus_backend.community.cursor import CommunityCursor
from test_community_api import POSTS, PROFILE, USERS, student, headers, post, comment, read, error
from test_profile import account
from test_subscriptions import NOW


def test_cursor_size_does_not_grow_with_feed_size():
    codec = CommunityCursor(b'cursor-size-test')
    rows = [{'sequence': index} for index in range(1, 2001)]
    _, cursor = codec.page(rows, 'a' * 64, 1, as_of=123)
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


def test_post_edits_and_withdrawals_do_not_reject_cursor(app, client):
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
    # Content edits alone must not invalidate the signed query binding.
    read(client.patch(f"{POSTS}/{second['post_id']}", headers=headers(auth),
                      json={'post_type': 'answer', 'expected_version': 2}))
    read(client.get(POSTS, params={'cursor': cursor}))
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


@pytest.mark.parametrize('status', ['removed', 'pending'])
def test_hidden_post_keyword_changes_cannot_be_probed_through_cursors(app, client, status):
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore
    app.state.clock = lambda: NOW
    auth = student(client)
    for index in range(3):
        post(client, auth, body=f'public needle {index}')
    filters = {'q': 'needle', 'limit': 1}
    before = read(client.get(POSTS, params=filters))
    hidden = post(client, auth, body='private value')
    with app.state.session_factory() as db:
        store = SQLAlchemyCommunityStore(db)
        with store.transaction():
            store.set_post_status(hidden['post_id'], status)
    # A higher hidden sequence is not a public pagination boundary.
    fresh = read(client.get(POSTS, params=filters))
    assert fresh == before
    with app.state.session_factory() as db:
        store = SQLAlchemyCommunityStore(db)
        with store.transaction():
            assert store.update_post(hidden['post_id'], {'body': 'private needle value'}, 2)
    continued = read(client.get(POSTS, params=filters | {'cursor': before['next_cursor']}))
    assert len(continued['items']) == 1
    assert continued['items'][0]['post_id'] != before['items'][0]['post_id']
    assert read(client.get(POSTS, params=filters)) == before


@pytest.mark.parametrize('selection', ['following_only', 'bookmarked_only'])
def test_unrelated_edits_and_soft_deletes_preserve_selected_pagination(app, client, selection):
    from test_community_api import save_questionnaire, questionnaire_body
    auth = student(client)
    read(save_questionnaire(client, auth, questionnaire_body(answers={'q1': ['q1_1']})))
    with TestClient(app) as friend:
        friend_auth = student(friend, 'selected-feed-author@example.com')
        posts = [post(friend, friend_auth, body=f'needle {i}', post_type='answer') for i in range(4)]
        if selection == 'following_only':
            read(client.put(f"{USERS}/{friend_auth['user']['id']}/follow", headers=headers(auth), json={'following': True}))
        else:
            for item in posts:
                read(client.put(f"{POSTS}/{item['post_id']}/bookmark", headers=headers(auth), json={'bookmarked': True}))
        unrelated = post(client, auth, body='other text', post_type='help')
        filters = {selection: 'true', 'q': 'needle', 'sort': 'recommended'}
        expected = [p['post_id'] for p in read(client.get(POSTS, params=filters))['items']]
        first = read(client.get(POSTS, params=filters | {'limit': 1}))
        read(client.patch(f"{POSTS}/{unrelated['post_id']}", headers=headers(auth),
                          json={'body': 'needle unrelated edit', 'post_type': 'answer', 'expected_version': 1}))
        assert friend.delete(f'{POSTS}/{expected[1]}', headers=headers(friend_auth)).status_code == 204
        seen = [item['post_id'] for item in first['items']]
        cursor = first['next_cursor']
        while cursor:
            page = read(client.get(POSTS, params=filters | {'limit': 1, 'cursor': cursor}))
            seen.extend(item['post_id'] for item in page['items'])
            cursor = page['next_cursor']
        assert seen == [expected[0], *expected[2:]]
        assert len(seen) == len(set(seen))


@pytest.mark.parametrize('changes', [{}, {'body': '校内交流'}, {'topic_tags': ['competition']},
                                    {'post_type': None}, {'body': '　校内交流　', 'topic_tags': ['competition', 'competition']}])
def test_noop_post_edits_preserve_version_but_stale_versions_fail(client, changes):
    auth = student(client)
    original = post(client, auth)
    path = f"{POSTS}/{original['post_id']}"
    result = read(client.patch(path, headers=headers(auth), json=changes | {'expected_version': 1}))
    assert result == original
    updated = read(client.patch(path, headers=headers(auth), json={'body': '实际变更', 'expected_version': 1}))
    assert updated['version'] == 2
    error(client.patch(path, headers=headers(auth), json=changes | {'expected_version': 1}), 409, 'version_conflict')
    assert read(client.get(path)) == updated


@pytest.mark.parametrize('query,body', [('icpc', '准备 ICPC'), ('python', '学习 Python'), ('STRASSE', 'Straße 交流')])
def test_search_casefold_matches_content_and_cursor_binding(client, query, body):
    auth = student(client)
    for _ in range(2):
        post(client, auth, body=body)
    first = read(client.get(POSTS, params={'q': query, 'limit': 1}))
    assert len(first['items']) == 1
    assert first['next_cursor']
    second = read(client.get(POSTS, params={'q': f'  {query.swapcase()}  ', 'cursor': first['next_cursor']}))
    assert len(second['items']) == 1
    assert second['items'][0]['post_id'] != first['items'][0]['post_id']
    assert second['next_cursor'] is None


def test_moderation_checks_versions_before_resolving_or_replaying(app, client):
    from uuid import UUID
    from campus_backend.core.errors import AppError
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore
    from test_community_api import REPORTS, moderate
    auth = student(client)
    post_id = post(client, auth)['post_id']
    report_id = read(client.post(REPORTS, headers=headers(auth, 'versioned-report'),
                     json={'target_type': 'post', 'target_id': post_id, 'reason': '请核查这条内容'}), 201)['report_id']
    with app.state.session_factory() as db:
        initial = SQLAlchemyCommunityStore(db).get_report(report_id)
    assert initial['version'] == 1
    assert initial['change_id'] is None
    with pytest.raises(AppError) as stale:
        moderate(app, report_id, 'remove', expected_version=2)
    assert (stale.value.status_code, stale.value.code) == (409, 'version_conflict')
    assert read(client.get(f'{POSTS}/{post_id}'))['status'] == 'visible'
    for invalid in ('', '\u3000\u0085', 'x' * 201, '\ud800', None):
        with pytest.raises(AppError) as invalid_reason:
            moderate(app, report_id, 'keep', reason=invalid)
        assert invalid_reason.value.status_code == 422
    resolution = moderate(app, report_id, 'keep', reason='\u3000' + '😀' * 200 + '\u0085')
    assert resolution['version'] == 2
    assert str(UUID(resolution['change_id'])) == resolution['change_id']
    assert resolution['resolution_reason'] == '😀' * 200
    assert (resolution['status'], resolution['action']) == ('resolved', 'keep')
    with pytest.raises(AppError) as stale:
        moderate(app, report_id, 'keep', expected_version=1)
    assert (stale.value.status_code, stale.value.code) == (409, 'version_conflict')
    assert moderate(app, report_id, 'keep', expected_version=2) == resolution
    with pytest.raises(AppError) as already_resolved:
        moderate(app, report_id, 'remove', expected_version=2)
    assert already_resolved.value.status_code == 409
    with app.state.session_factory() as db:
        assert SQLAlchemyCommunityStore(db).get_report(report_id) == resolution
    assert read(client.get(f'{POSTS}/{post_id}'))['status'] == 'visible'


@pytest.mark.parametrize('sort', ['recommended', 'latest'])
def test_community_preference_changes_are_bound_in_both_sort_modes(client, sort):
    from test_community_api import save_questionnaire, questionnaire_body
    auth = student(client)
    for _ in range(2):
        post(client, auth)
    first = read(client.get(POSTS, params={'sort': sort, 'limit': 1}))
    read(save_questionnaire(client, auth, questionnaire_body(answers={'q1': ['q1_1']})))
    error(client.get(POSTS, params={'sort': sort, 'cursor': first['next_cursor']}), 409, 'list_changed')


@pytest.mark.parametrize('status', ['removed', 'pending'])
def test_keyword_edits_to_hidden_posts_inside_boundary_leave_same_next_page(app, client, status):
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore
    app.state.clock = lambda: NOW
    auth = student(client)
    hidden = post(client, auth, body='private value')
    with app.state.session_factory() as db:
        store = SQLAlchemyCommunityStore(db)
        with store.transaction():
            store.set_post_status(hidden['post_id'], status)
    for i in range(3):
        post(client, auth, body=f'public needle {i}')
    filters = {'q': 'needle', 'limit': 1}
    first = read(client.get(POSTS, params=filters))
    continuation = filters | {'cursor': first['next_cursor']}
    before = read(client.get(POSTS, params=continuation))
    with app.state.session_factory() as db:
        store = SQLAlchemyCommunityStore(db)
        with store.transaction():
            assert store.update_post(hidden['post_id'], {'body': 'private needle value'}, 2)
    assert read(client.get(POSTS, params=continuation)) == before
    assert read(client.get(POSTS, params=filters)) == first
