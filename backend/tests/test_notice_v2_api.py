"""Module 5 HTTP contracts against real accounts, stored versions and decisions."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notices.persistence.models import Notice, NoticeVersion
from test_subscriptions import insert, NOW, COLLEGE, SCHOOL_SOURCE
from test_questionnaire import account, save, body
from test_profile import account as empty_account

BASE = '/v2/me/notices'
CARD = {'notice_id', 'content_version', 'category', 'title', 'source_name', 'source_url',
        'published_at', 'body_status', 'updating', 'starred', 'follow_version', 'read',
        'contest_badge', 'q4_match', 'open_state', 'closes_at'}


def setup(app, client, *, complete=True, answers=None):
    app.state.clock = lambda: NOW
    auth = account(client) if complete else empty_account(client)
    if complete:
        response = save(client, auth, body(answers=answers or {'q2': ['q2_1', 'q2_6']}))
        assert response.status_code == 200, response.text
    return auth


def notice(app, key='n', **kwargs):
    from campus_backend.core.artifacts import make_artifact
    insert(app, key, **kwargs)
    with app.state.session_factory.begin() as db:
        row = db.get(NoticeVersion, (key, 'v1'))
        payload = row.document['payload'] | {'source_name': '学校',
                    'source_url': 'https://example.org/'+key, 'assets': []}
        row.document = make_artifact('document', key, 'v1', payload, now=NOW)
        row.raw = make_artifact('raw', key, 'v1', payload, now=NOW)


def ids(response):
    assert response.status_code == 200, response.text
    return [item['notice_id'] for item in response.json()['items']]


def follow(client, auth, key, starred=True, version=0):
    return client.put(f'/v1/me/notices/{key}/follow', json={'starred': starred, 'expected_version': version},
                      headers={'X-CSRF-Token': auth['csrf_token']})


def test_default_subscription_card_and_detail_contract(app, client):
    auth = setup(app, client)
    notice(app, closes_at='2026-12-03T17:00:00+08:00', open_state='open')
    page = client.get(BASE)
    assert ids(page) == ['n']
    card = page.json()['items'][0]
    assert set(card) == CARD
    assert card | {} == dict(notice_id='n', content_version='v1', category='daily',
        title='本科生奖学金申请通知', source_name='学校', source_url='https://example.org/n',
        published_at='2026-11-28', body_status='complete', updating=False, starred=False,
        follow_version=0, read=False, contest_badge=None, q4_match=False, open_state='open',
        closes_at='2026-12-03T17:00:00+08:00')
    detail = client.get(BASE+'/n')
    assert detail.status_code == 200
    assert set(detail.json()) == CARD | {'content', 'assets', 'access_reason'}
    assert {k: detail.json()[k] for k in CARD} == card
    assert detail.json()['read'] is False
    assert follow(client, auth, 'n').status_code == 200
    assert client.get(BASE+'/n').json()['follow_version'] == 1


@pytest.mark.parametrize('view', ['browse', 'following'])
def test_no_profile_uses_csu_unknown_identity_and_no_badge(app, client, view):
    auth = setup(app, client, complete=False)
    notice(app, 'n', source_id=SCHOOL_SOURCE, category='competition', contest_id='C01', contest_policy='unverified',
           open_state='closed', audience=[dict(school_id='csu', college_ids=[COLLEGE],
           major_ids=['unknown-major'], grades=[4], admission_years=[2024])])
    with app.state.session_factory.begin() as db:
        row = db.get(NoticeVersion, ('n','v1'))
        row.document = row.document | {'payload': row.document['payload'] | {'title':'2026年全国大学生数学建模竞赛报名'}}
    notice(app, 'other', audience=[dict(school_id='other', college_ids=[], major_ids=[], grades=[], admission_years=[])])
    assert follow(client, auth, 'n').status_code == 200
    page = client.get(BASE, params={'view':view})
    assert ids(page) == ['n']
    card = page.json()['items'][0]
    assert (card['contest_badge'], card['q4_match'], card['open_state']) == (None, False, 'closed')
    assert client.get(BASE+'/n').status_code == 200
    error = client.get(BASE)
    assert error.status_code == 422
    assert error.json()['error']['code'] == 'profile_incomplete'


@pytest.mark.parametrize('view', ['subscribed', 'browse', 'following'])
def test_filters_before_paging_find_101st_daily(app, client, view):
    auth = setup(app, client)
    for n in range(101):
        notice(app, f'n{n:03}', category='competition' if n < 100 else 'daily')
    assert follow(client, auth, 'n100').status_code == 200
    assert ids(client.get(BASE, params={'view':view, 'category':'daily', 'limit':1})) == ['n100']
    assert ids(client.get(BASE, params={'view':'following'})) == ['n100']
    assert follow(client, auth, 'n100', False, 1).status_code == 200
    assert ids(client.get(BASE, params={'view':'following'})) == []


@pytest.mark.parametrize('view', ['subscribed', 'browse', 'following'])
def test_stable_pages_ties_nulls_and_new_arrivals(app, client, view):
    auth = setup(app, client)
    for key, date in [('a','2026-11-28'), ('b','2026-11-28'), ('c',None), ('d',None)]:
        notice(app, key, published=date)
        if view == 'following':
            assert follow(client, auth, key).status_code == 200
    page = client.get(BASE, params={'view':view, 'limit':1})
    found = ids(page)
    notice(app, 'new', published='2026-11-27', first=NOW+timedelta(seconds=1))
    app.state.clock = lambda: NOW+timedelta(seconds=2)
    if view == 'following':
        assert follow(client, auth, 'new').status_code == 200
    while page.json()['next_cursor']:
        page = client.get(BASE, params={'view':view, 'limit':1, 'cursor':page.json()['next_cursor']})
        found += ids(page)
    assert found == ['a','b','c','d']
    assert ids(client.get(BASE, params={'view':view})) == ['a','b','new','c','d']


@pytest.mark.parametrize('change', [{'view':'browse'}, {'category':'daily'}, {'q4_match':'true'}, {'contest_badge':'confirmed'}])
def test_cursor_binds_view_and_filters(app, client, change):
    setup(app, client)
    notice(app, 'a'); notice(app, 'b')
    cursor = client.get(BASE, params={'limit':1}).json()['next_cursor']
    response = client.get(BASE, params={'cursor':cursor, **change})
    assert response.status_code == 409
    assert response.json()['error']['code'] == 'list_changed'


@pytest.mark.parametrize('params', [{'view':'bad'}, {'category':'bad'}, {'q4_match':'false'}, {'q4_match':'1'},
                                   {'contest_badge':'bad'}, {'limit':0}, {'limit':101}, {'cursor':'garbage'}])
def test_invalid_queries(app, client, params):
    setup(app, client)
    response = client.get(BASE, params=params)
    assert response.status_code == 422
    if 'cursor' in params:
        assert response.json()['error']['code'] == 'invalid_cursor'


def test_mild_visibility_and_closed_history_shared_by_v1_v2(app, client):
    auth = setup(app, client, answers={'q2':['q2_7']})
    notice(app, 'unknown-cohort', audience=[dict(school_id='csu',college_ids=[COLLEGE],major_ids=[],grades=[],admission_years=[2024])])
    notice(app, 'closed', open_state='closed')
    notice(app, 'review', admission='review', category=None)
    notice(app, 'excluded', admission='excluded', category=None)
    notice(app, 'nobody', audience=[])
    notice(app, 'mismatch', audience=[dict(school_id='csu',college_ids=['other'],major_ids=[],grades=[],admission_years=[2024])])
    assert ids(client.get(BASE)) == []
    for path in [BASE+'?view=browse', '/v1/me/notices']:
        assert set(ids(client.get(path))) == {'unknown-cohort', 'closed'}
    for key in ['unknown-cohort', 'closed']:
        assert client.get(BASE+'/'+key).status_code == 200
        assert client.get('/v1/me/notices/'+key).status_code == 200
        assert follow(client, auth, key).status_code == 200
    for key in ['review', 'excluded', 'nobody', 'mismatch', 'missing']:
        assert client.get(BASE+'/'+key).status_code == 404
        assert client.get('/v1/me/notices/'+key).status_code == 404
        assert follow(client, auth, key).status_code == 404
    assert set(ids(client.get('/v1/me/follows'))) == {'unknown-cohort','closed'}


def test_detail_public_assets_and_old_available_version(app, client):
    setup(app, client)
    notice(app)
    with app.state.session_factory.begin() as db:
        db.get(Notice, 'n').latest_version = 'v2'
        row = db.get(NoticeVersion, ('n','v1'))
        row.document = row.document | {'payload':row.document['payload'] | {'body_status':'full', 'assets':[
            {'filename':'a.pdf','url':'https://example.org/a.pdf','role':'attachment','status':'downloaded','path':'/private/cache/a.pdf'},
            {'filename':'b.pdf','url':'https://example.org/b.pdf','role':'attachment','status':'failed','error':'/private/cache/b.pdf'},
            {'filename':'page.html','url':'https://example.org','role':'original_html','status':'downloaded'},
            {'filename':'secret','url':'file:///private/cache/secret','role':'attachment','status':'downloaded'}]}}
    item = client.get(BASE+'/n').json()
    assert item['updating'] is True and item['content_version'] == 'v1'
    assert item['body_status'] == 'complete'
    assert item['assets'] == [dict(filename='a.pdf',url='https://example.org/a.pdf',status='available'),
                              dict(filename='b.pdf',url='https://example.org/b.pdf',status='unavailable')]
    assert '/private/' not in str(item)


def test_withdrawal_during_paging_is_immediate(app, client):
    setup(app, client)
    notice(app, 'a'); notice(app, 'b'); notice(app, 'c')
    cursor = client.get(BASE, params={'limit':1}).json()['next_cursor']
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('b','v1'))
        row.decision = row.decision | {'admission':'excluded','category':None,'version':2}
    assert ids(client.get(BASE, params={'cursor':cursor})) == ['c']
    assert client.get(BASE+'/b').status_code == 404


def test_unconfigured_user_requires_login(client):
    assert client.get(BASE).status_code == 401
    assert client.get(BASE+'/missing').status_code == 401
