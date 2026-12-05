"""Module 5 HTTP boundaries across persisted accounts, decisions and content versions."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from campus_backend.core.artifacts import make_artifact
from campus_backend.follows.persistence.models import NoticeFollow
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notice_decisions.persistence.repository import DecisionStore
from campus_backend.notices.persistence.models import Notice, NoticeRead, NoticeVersion
from campus_backend.subscriptions.service import SubscriptionService
from test_notice_api import seed_notice
from test_notice_read_api import write as mark_read
from test_notice_v2_api import BASE, follow, ids, notice, setup
from test_profile import account as register, save as save_profile
from test_questionnaire import body, save as save_questionnaire
from test_subscription_contests import policy
from test_subscriptions import COLLEGE, NOW

VIEWS = ('subscribed', 'browse', 'following')
PREFERENCES = {'q2': ['q2_1', 'q2_6'], 'q4': ['q4_2']}


def feed(client, view, **params):
    return client.get(BASE, params={'view': view, **params})


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()['error']['code'] == code


def update_document(app, key, **fields):
    with app.state.session_factory.begin() as db:
        version = db.get(NoticeVersion, (key, 'v1'))
        version.document = version.document | {'payload': version.document['payload'] | fields}


@pytest.mark.parametrize('view', VIEWS)
def test_contest_badge_and_q4_filters_intersect_before_paging(app, client, view):
    auth = setup(app, client, answers=PREFERENCES)
    DecisionStore(app.state.session_factory).set_policy(
        policy(edition='2025', expected_version=0), actor='maintainer', now=NOW,
    )
    contests = [
        ('badge-only', 'C03', '2026年全国大学生统计建模大赛报名'),
        ('outside-table', None, '2026年校园棋艺竞赛报名'),
        ('professional-confirmed', 'C01', '2025年全国大学生数学建模竞赛报名'),
        ('unverified-a', 'C01', '2026年全国大学生数学建模竞赛报名'),
        ('unverified-b', 'C01', '2026年全国大学生数学建模竞赛校内报名安排'),
    ]
    for key, contest_id, title in contests:
        notice(app, key, category='competition', contest_id=contest_id, contest_policy='unverified')
        update_document(app, key, title=title)
        assert follow(client, auth, key).status_code == 200

    assert ids(feed(client, view)) == [key for key, _, _ in contests]
    assert ids(feed(client, view, contest_badge='unverified')) == ['badge-only', 'unverified-a', 'unverified-b']
    assert ids(feed(client, view, q4_match='true')) == ['professional-confirmed', 'unverified-a', 'unverified-b']

    filters = dict(category='competition', q4_match='true', contest_badge='unverified', limit=1)
    first = feed(client, view, **filters)
    assert ids(first) == ['unverified-a']
    card = first.json()['items'][0]
    assert card['q4_match'] is True
    assert card['contest_badge'] == {
        'college_id': COLLEGE, 'contest_id': 'C01', 'status': 'unverified', 'label': '在册待核',
    }

    cursor = first.json()['next_cursor']
    assert cursor
    second = feed(client, view, cursor=cursor, **filters)
    assert ids(second) == ['unverified-b']
    assert second.json()['next_cursor'] is None

    response = client.get(f'{BASE}/outside-table')
    assert response.status_code == 200, response.text
    assert response.json()['contest_badge'] is None
    assert response.json()['q4_match'] is False


def cursor_fixture(app, client, view):
    auth = setup(app, client, answers=PREFERENCES)
    for key in ('a', 'b'):
        notice(app, key)
        if view == 'following':
            assert follow(client, auth, key).status_code == 200
    page = feed(client, view, limit=1)
    assert ids(page) == ['a']
    cursor = page.json()['next_cursor']
    assert cursor
    return auth, cursor


def profile_fields(client):
    response = client.get('/v1/me/profile')
    assert response.status_code == 200, response.text
    profile = response.json()['profile']
    return {field: profile[field] for field in ('school_id', 'college_id', 'major_id', 'grade')}


@pytest.mark.parametrize('view', VIEWS)
def test_cursor_rejects_other_account_with_same_preferences(app, client, view):
    _, cursor = cursor_fixture(app, client, view)
    same_profile = profile_fields(client)
    with TestClient(app) as other:
        auth = register(other, 'other-student@example.com')
        response = save_profile(other, auth, same_profile | {'expected_version': 0})
        assert response.status_code == 200, response.text
        response = save_questionnaire(other, auth, body(answers=PREFERENCES))
        assert response.status_code == 200, response.text
        if view == 'following':
            for key in ('a', 'b'):
                assert follow(other, auth, key).status_code == 200
        assert_error(feed(other, view, cursor=cursor), 409, 'list_changed')


@pytest.mark.parametrize('view', VIEWS)
@pytest.mark.parametrize('change', ['admission_year', 'q2', 'q4'])
def test_cursor_rejects_relevant_profile_or_questionnaire_change(app, client, view, change):
    auth, cursor = cursor_fixture(app, client, view)
    if change == 'admission_year':
        update = profile_fields(client) | {'admission_year': 2024, 'expected_version': 1}
        response = save_profile(client, auth, update)
    else:
        selection = ['q2_6'] if change == 'q2' else ['q4_3']
        update = body(expected_version=1, answers={change: selection})
        response = save_questionnaire(client, auth, update, key='change-list-preferences')
    assert response.status_code == 200, response.text
    assert_error(feed(client, view, cursor=cursor), 409, 'list_changed')


@pytest.mark.parametrize('view', VIEWS)
def test_cursor_survives_signature_and_unrelated_questionnaire_change(app, client, view):
    auth, cursor = cursor_fixture(app, client, view)
    response = save_questionnaire(client, auth, body(expected_version=1, signature='刚学完线性代数'),
                                  key='change-signature-only')
    assert response.status_code == 200, response.text
    assert ids(feed(client, view, cursor=cursor)) == ['b']

    response = save_questionnaire(client, auth, body(expected_version=2, answers={'q3': ['q3_1']}),
                                  key='change-community-preference')
    assert response.status_code == 200, response.text
    assert ids(feed(client, view, cursor=cursor)) == ['b']


def publish_new_version(db, key):
    source = db.get(Notice, key)
    old = db.get(NoticeVersion, (key, 'v1'))
    payload = old.document['payload'] | {'title': '奖学金补充通知', 'published_at': '2026-11-29'}
    db.add(NoticeVersion(
        notice_id=key, content_version='v2',
        raw=make_artifact('raw', key, 'v2', payload, now=NOW),
        document=make_artifact('document', key, 'v2', payload, now=NOW),
        created_at=NOW.timestamp(), processed_at=NOW.timestamp(),
    ))
    db.flush()
    decision = db.get(DecisionRow, (key, 'v1')).decision
    db.add(DecisionRow(notice_id=key, content_version='v2', decision=decision | {'content_version': 'v2'},
                       topic=[], method='rules', corrected=True))
    source.current_version = source.latest_version = 'v2'


@pytest.mark.parametrize('change', ['excluded', 'content_version'])
def test_subscription_reselects_after_change_between_refs_and_cards(app, client, monkeypatch, change):
    setup(app, client)
    for key in ('a', 'b', 'c', 'd'):
        notice(app, key)
    first = feed(client, 'subscribed', limit=1)
    assert ids(first) == ['a']
    cursor = first.json()['next_cursor']
    assert cursor

    subscribed = SubscriptionService.subscribed
    changed = False

    def subscribed_then_change(service, user_id, **options):
        nonlocal changed
        page = subscribed(service, user_id, **options)
        if not changed:
            assert page['items'][0]['notice_id'] == 'b'
            assert page['items'][0]['content_version'] == 'v1'
            with app.state.session_factory.begin() as db:
                if change == 'excluded':
                    decision = db.get(DecisionRow, ('b', 'v1'))
                    decision.decision = decision.decision | {'admission': 'excluded', 'category': None, 'version': 2}
                else:
                    publish_new_version(db, 'b')
            changed = True
        return page

    monkeypatch.setattr(SubscriptionService, 'subscribed', subscribed_then_change)
    second = feed(client, 'subscribed', limit=1, cursor=cursor)
    if change == 'excluded':
        assert ids(second) == ['c']
        remaining = ['d']
    else:
        assert ids(second) == ['b']
        card = second.json()['items'][0]
        assert (card['content_version'], card['title'], card['published_at'], card['updating']) == (
            'v2', '奖学金补充通知', '2026-11-29', False,
        )
        remaining = ['c', 'd']
    next_cursor = second.json()['next_cursor']
    assert next_cursor
    third = feed(client, 'subscribed', limit=2, cursor=next_cursor)
    assert ids(third) == remaining
    assert third.json()['next_cursor'] is None


@pytest.mark.parametrize(('status', 'visible_content'), [
    ('title_only', ''),
    ('partial', '已取得的部分正文。'),
])
def test_incomplete_detail_explains_access_and_has_no_invented_deadline(app, client, status, visible_content):
    setup(app, client)
    notice(app)
    update_document(app, 'n', body_status=status, content='已取得的部分正文。')

    response = client.get(f'{BASE}/n')
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail['body_status'] == status
    assert detail['content'] == visible_content
    assert '官方原文' in detail['access_reason']
    assert detail['source_url'] == 'https://example.org/n'
    assert (detail['open_state'], detail['closes_at']) == ('unknown', None)


def test_passing_deadline_retains_browse_and_following_history(app, client):
    auth = setup(app, client)
    closes_at = (NOW + timedelta(seconds=1)).isoformat()
    notice(app, open_state='open', closes_at=closes_at)
    assert follow(client, auth, 'n').status_code == 200
    assert ids(feed(client, 'subscribed')) == ['n']

    app.state.clock = lambda: NOW + timedelta(seconds=2)
    assert ids(feed(client, 'subscribed')) == []
    for view in ('browse', 'following'):
        page = feed(client, view)
        assert ids(page) == ['n']
        card = page.json()['items'][0]
        assert (card['open_state'], card['closes_at'], card['starred']) == ('closed', closes_at, True)
    assert client.get(f'{BASE}/n').status_code == 200


def test_public_follow_noop_preserves_version_and_rejects_stale_write(app, client):
    auth = setup(app, client, complete=False)
    notice(app)
    user_id = client.get('/v1/auth/session').json()['user']['id']

    initial = follow(client, auth, 'n', starred=False, version=0)
    assert initial.status_code == 200, initial.text
    assert initial.json() == {'notice_id': 'n', 'starred': False, 'followed_at': None, 'version': 0}
    with app.state.session_factory() as db:
        assert db.get(NoticeFollow, (user_id, 'n')) is None

    starred = follow(client, auth, 'n', version=0)
    assert starred.status_code == 200, starred.text
    assert starred.json()['version'] == 1
    app.state.clock = lambda: NOW + timedelta(seconds=1)
    assert_error(follow(client, auth, 'n', version=0), 409, 'version_conflict')
    repeated = follow(client, auth, 'n', version=1)
    assert repeated.status_code == 200, repeated.text
    assert repeated.json() == starred.json()

    detail = client.get(f'{BASE}/n').json()
    assert (detail['starred'], detail['follow_version']) == (True, 1)


def test_account_without_profile_cannot_browse_open_or_read_other_school_source(app, client):
    store = seed_notice(app, school_id='other-school', notice_id='other')
    other = store.get('other')
    assert other['school_id'] == 'other-school'
    assert other['decision']['admission'] == 'eligible'
    # A notice about CSU students on another school's official source is still out of scope.
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('other', 'v1'))
        row.decision = row.decision | {'audience': [dict(
            school_id='csu', college_ids=[], major_ids=[], grades=[], admission_years=[],
        )]}
        row.corrected = True
    auth = setup(app, client, complete=False)
    assert client.get('/v1/me/profile').json()['profile'] is None
    notice(app, 'local')

    assert ids(feed(client, 'browse')) == ['local']
    assert_error(client.get(f'{BASE}/other'), 404, 'notice_not_found')
    assert_error(mark_read(client, auth, True, 'other'), 404, 'notice_not_found')
    assert mark_read(client, auth, True, 'local').status_code == 200
    user_id = client.get('/v1/auth/session').json()['user']['id']
    with app.state.session_factory() as db:
        assert db.get(NoticeRead, (user_id, 'other')) is None
