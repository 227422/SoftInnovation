"""Recommendation integration, stateless time boundaries and safe display fields."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from campus_backend.community.cursor import CommunityCursor, decode64
from test_community_api import (POSTS, POST_BODY, USERS, student, post, read, headers, error,
                                ids, notice)
from test_subscriptions import NOW


def test_recommended_cursor_freezes_time_and_excludes_new_author_posts(app, client):
    import json
    app.state.clock = lambda: NOW
    auth = student(client)
    for hours in (12, 6, 2, 0):
        app.state.clock = lambda hours=hours: NOW - timedelta(hours=hours)
        post(client, auth, body=f'发布于 {hours} 小时前')
    app.state.clock = lambda: NOW
    expected = ids(client.get(POSTS))
    first = read(client.get(POSTS, params={'limit': 1}))
    payload = json.loads(decode64(first['next_cursor'].split('.')[0]))
    assert set(payload) == {'v', 'query', 'as_of', 'boundary', 'last'}
    assert type(payload['as_of']) is int and payload['as_of'] == int(NOW.timestamp())
    # A later, backdated insert must not change earlier candidates' author penalties.
    app.state.clock = lambda: NOW - timedelta(hours=1)
    newcomer = post(client, auth)['post_id']
    app.state.clock = lambda: NOW + timedelta(hours=12)
    seen, cursor = [first['items'][0]['post_id']], first['next_cursor']
    while cursor:
        payload = json.loads(decode64(cursor.split('.')[0]))
        assert payload['as_of'] == int(NOW.timestamp())
        page = read(client.get(POSTS, params={'cursor': cursor, 'limit': 1}))
        seen.extend(p['post_id'] for p in page['items'])
        cursor = page['next_cursor']
        assert len(seen) <= len(expected), 'time drift repeated an already returned post'
    assert seen == expected
    assert newcomer not in seen
    assert newcomer in ids(client.get(POSTS))


@pytest.mark.parametrize('as_of', [-1, True, 1.5, None, 'now', 10 ** 100])
def test_cursor_rejects_invalid_signed_as_of(as_of):
    codec = CommunityCursor(b'as-of-validation')
    token = codec.encode('a' * 64, 1, (0, 'post'), as_of=as_of)
    from campus_backend.core.errors import AppError
    with pytest.raises(AppError) as caught:
        codec.decode(token, 'a' * 64)
    assert (caught.value.status_code, caught.value.code) == (422, 'invalid_cursor')


@pytest.mark.parametrize('interaction', ['like', 'bookmark'])
def test_visible_interactions_outside_search_inform_recommendations(app, client, interaction):
    app.state.clock = lambda: NOW
    author = student(client)
    # A small recency advantage wins before interaction; interest reverses it afterwards.
    research = post(client, author, body='target 科研', topic_tags=['research'])
    app.state.clock = lambda: NOW + timedelta(seconds=1)
    course = post(client, author, body='target 课程', topic_tags=['course'])
    # This source is beyond the search candidates' sequence boundary, but is still an interest signal.
    source = post(client, author, body='兴趣来源', topic_tags=['research'])
    with TestClient(app) as viewer:
        reader = student(viewer, 'implicit-reader@example.com')
        filters = {'q': 'target'}
        assert ids(viewer.get(POSTS, params=filters)) == [course['post_id'], research['post_id']]
        field = 'liked' if interaction == 'like' else 'bookmarked'
        read(viewer.put(f"{POSTS}/{source['post_id']}/{interaction}",
                        headers=headers(reader), json={field: True}))
        assert ids(viewer.get(POSTS, params=filters)) == [research['post_id'], course['post_id']]
        # Withdrawal removes the signal even though its relationship row remains.
        assert client.delete(f"{POSTS}/{source['post_id']}", headers=headers(author)).status_code == 204
        assert ids(viewer.get(POSTS, params=filters)) == [course['post_id'], research['post_id']]


def test_following_boosts_fresh_author_without_changing_latest(app, client):
    app.state.clock = lambda: NOW
    author = student(client)
    followed = post(client, author)
    with TestClient(app) as other:
        other_auth = student(other, 'other-ranked-author@example.com')
        app.state.clock = lambda: NOW + timedelta(seconds=1)
        newest = post(other, other_auth)
        with TestClient(app) as viewer:
            reader = student(viewer, 'follow-ranking-reader@example.com')
            assert ids(viewer.get(POSTS)) == [newest['post_id'], followed['post_id']]
            read(viewer.put(f"{USERS}/{author['user']['id']}/follow",
                            headers=headers(reader), json={'following': True}))
            assert ids(viewer.get(POSTS)) == [followed['post_id'], newest['post_id']]
            assert ids(viewer.get(POSTS, params={'sort': 'latest'})) == [newest['post_id'], followed['post_id']]


@pytest.mark.parametrize('legacy_replay', [False, True])
def test_display_fields_cover_create_edit_detail_list_and_old_replay(app, client, legacy_replay):
    from campus_backend.community.persistence.models import CommunityIdempotency
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    app.state.clock = lambda: NOW
    auth = student(client)
    notice(app, 'linked-readable')
    payload = POST_BODY | {'notice_id': 'linked-readable', 'contest_id': 'A08'}
    request_headers = headers(auth, 'readable-fields-replay')
    created = read(client.post(POSTS, headers=request_headers, json=payload), 201)
    expected = {'notice_title': '本科生奖学金申请通知', 'contest_name': '中南大学大学生软件创新大赛'}
    assert {key: created[key] for key in expected} == expected
    path = f"{POSTS}/{created['post_id']}"
    for result in (read(client.get(path)), read(client.get(POSTS))['items'][0],
                   read(client.patch(path, headers=headers(auth), json={'expected_version': 1}))):
        assert {key: result[key] for key in expected} == expected
    # Legacy idempotency JSON has neither new field. It still gains safe current display data.
    if legacy_replay:
        with app.state.session_factory.begin() as db:
            replay = db.get(CommunityIdempotency, (auth['user']['id'], 'posts', 'readable-fields-replay'))
            replay.result = {k: v for k, v in replay.result.items() if k not in expected}
    assert read(client.post(POSTS, headers=request_headers, json=payload), 201)['notice_title'] == expected['notice_title']
    # Withdrawal makes NoticeReader return not found, including for stored replay titles.
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('linked-readable', 'v1'))
        row.decision = row.decision | {'admission': 'excluded', 'category': None, 'version': 2}
    for result in (read(client.get(path)), read(client.get(POSTS))['items'][0],
                   read(client.patch(path, headers=headers(auth), json={'expected_version': 1})),
                   read(client.post(POSTS, headers=request_headers, json=payload), 201)):
        assert result['notice_title'] is None
        assert result['contest_name'] == expected['contest_name']
    empty = post(client, auth)
    assert empty['notice_title'] is None and empty['contest_name'] is None
    error(client.post(POSTS, headers=headers(auth, 'readonly-titles'),
                      json=POST_BODY | {'notice_title': '客户端伪造'}), 422)
    error(client.patch(path, headers=headers(auth), json={'expected_version': 1, 'contest_name': '伪造'}), 422)


def test_notice_title_visibility_uses_reader_not_post_author(app, client):
    app.state.clock = lambda: NOW
    auth = student(client)
    notice(app, 'grade-only', audience=[{'school_id': 'csu', 'college_ids': [], 'major_ids': [],
                                        'grades': [2], 'admission_years': []}])
    created = post(client, auth, notice_id='grade-only', contest_id='A02')
    with TestClient(app) as other:
        other_auth = student(other, 'different-grade@example.com')
        read(other.patch('/v1/me/profile', headers=headers(other_auth, 'change-reader-grade'),
                         json={'school_id': 'csu', 'college_id': 'csu-college-70de3a80ef24d4d4',
                               'major_id': 'csu-college-70de3a80ef24d4d4-080901-59318b4c25',
                               'grade': 3, 'expected_version': 1}))
        for result in (read(other.get(f"{POSTS}/{created['post_id']}")), read(other.get(POSTS))['items'][0]):
            assert result['notice_title'] is None
            assert result['contest_name'] == '国际大学生程序设计竞赛 ICPC'
            assert '本科生奖学金申请通知' not in str(result)
