"""Personal subscriptions exercised against persisted notices and decisions."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from campus_backend.core.errors import AppError
from campus_backend.notices.persistence.models import Notice, NoticeVersion
from campus_backend.notice_decisions.persistence.models import DecisionRow

NOW = datetime(2026, 11, 29, 2, tzinfo=timezone.utc)
COLLEGE = 'csu-college-70de3a80ef24d4d4'
IDENTITY = dict(school_id='csu', college_id=COLLEGE, major_id='major', grade=1, admission_year=None)
OWN_SOURCE = 'csu-cse-eabf451238db'
SCHOOL_SOURCE = 'csu-bksy-26e95e730347'


def insert(app, key, *, published='2026-11-28', first=None, processed=None, source_id=None, **decision):
    first = first or NOW - timedelta(days=1)
    processed = processed or first
    source_id = source_id or (OWN_SOURCE if decision.get('category') == 'competition' else SCHOOL_SOURCE)
    payload = dict(title='本科生奖学金申请通知', content='中南大学全体本科生可申请。',
                   source_id=source_id, school_id='csu', published_at=published, body_status='complete', segments=[])
    doc = dict(content_version='v1', notice_id=key, payload=payload)
    value = dict(notice_id=key, content_version='v1', version=1, admission='eligible', category='daily',
                 audience=None, open_state='unknown', closes_at=None, contest_id=None,
                 contest_policy='not_applicable', competition_matches=[], reason='学生通知', evidence=[])
    value.update(decision)
    with app.state.session_factory.begin() as db:
        db.add(Notice(id=key, school_id='csu', source_id=source_id, source_url='https://example.org/'+key,
                      title=payload['title'], first_seen_at=first.timestamp(), last_seen_at=first.timestamp(),
                      latest_version='v1', current_version='v1', fetch_status='complete'))
        db.flush()
        db.add(NoticeVersion(notice_id=key, content_version='v1', raw=doc, document=doc,
                             created_at=first.timestamp(), processed_at=processed.timestamp()))
        db.flush()
        db.add(DecisionRow(notice_id=key, content_version='v1', decision=value, topic=[],
                           method='rules', corrected=True))


def service(app, *, profile=None, answers=None, key=b'test-only-injected-key', clock=None):
    from campus_backend.subscriptions.service import SubscriptionService
    from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    identity = dict(IDENTITY if profile is None else profile)
    answers = answers if answers is not None else {'q2': ['q2_1', 'q2_6']}
    profiles = SimpleNamespace(get_profile=lambda user: identity)
    questionnaires = SimpleNamespace(get_questionnaire=lambda user: SimpleNamespace(answers=answers))
    return SubscriptionService(profiles, questionnaires, SQLAlchemyNoticeStore(app.state.session_factory),
                               DecisionStore(app.state.session_factory), clock=clock or (lambda: NOW), cursor_key=key)


def error(code, status, call):
    with pytest.raises(AppError) as exc:
        call()
    assert (exc.value.status_code, exc.value.code) == (status, code)


def test_mild_blacklist_and_deadline_passthrough(app):
    insert(app, 'unknown')
    insert(app, 'empty', audience=[])
    insert(app, 'review', admission='review', category=None)
    insert(app, 'closed', open_state='closed')
    insert(app, 'elapsed', closes_at=NOW.isoformat())
    insert(app, 'future', open_state='open', closes_at='2026-12-03T17:00:00+08:00')
    insert(app, 'not-subscribed', category='employment')
    page = service(app).subscribed('u')
    assert [r['notice_id'] for r in page['items']] == ['future', 'unknown']
    assert page['items'][0]['closes_at'] == '2026-12-03T17:00:00+08:00'
    assert page['items'][0]['open_state'] == 'open'
    assert page['items'][1]['closes_at'] is None
    assert page['next_cursor'] is None


@pytest.mark.parametrize('field', ['school_id', 'college_id', 'major_id', 'grade'])
def test_incomplete_profile_rejected_even_empty_subscription(app, field):
    error('profile_incomplete', 422, lambda: service(app, profile=IDENTITY | {field: None}, answers={}).subscribed('u'))


def test_unknown_cohort_does_not_cancel_college_mismatch(app):
    audience = [dict(school_id='csu', college_ids=[COLLEGE], major_ids=[], grades=[], admission_years=[2024])]
    insert(app, 'cohort', audience=audience)
    insert(app, 'other', audience=[audience[0] | {'college_ids': ['other']}])
    assert [r['notice_id'] for r in service(app).subscribed('u')['items']] == ['cohort']
    assert service(app, profile=IDENTITY | {'admission_year': 2025}).subscribed('u')['items'] == []


def test_stable_pages_over_100_ties_nulls_and_new_arrivals(app):
    for n in range(103):
        insert(app, f'n{n:03}', published=None if n >= 101 else '2026-11-28')
    s = service(app)
    page = s.subscribed('u', limit=20)
    found = [r['notice_id'] for r in page['items']]
    insert(app, 'new', first=NOW+timedelta(seconds=1), published='2026-11-01')
    s.clock = lambda: NOW+timedelta(seconds=2)
    while page['next_cursor']:
        page = s.subscribed('u', limit=20, cursor=page['next_cursor'])
        found.extend(r['notice_id'] for r in page['items'])
    assert found == [f'n{n:03}' for n in range(103)]
    assert 'new' in [r['notice_id'] for r in s.subscribed('u', limit=100, cursor=s.subscribed('u', limit=100)['next_cursor'])['items']]


def test_filter_before_pagination_and_no_default_q4_gate(app):
    for n in range(101):
        insert(app, f'n{n:03}', category='competition' if n < 100 else 'daily',
               contest_policy='unverified' if n < 100 else 'not_applicable')
    assert [r['notice_id'] for r in service(app).subscribed('u', category='daily')['items']] == ['n100']
    assert len(service(app).subscribed('u', category='competition')['items']) == 20
    assert service(app).subscribed('u', q4_match=True)['items'] == []


@pytest.mark.parametrize('change', [{'category':'daily'}, {'q4_match':True}, {'contest_badge':'confirmed'}])
def test_valid_cursor_with_changed_filters_is_conflict(app, change):
    insert(app, 'a'); insert(app, 'b')
    s = service(app)
    cursor = s.subscribed('u', limit=1)['next_cursor']
    error('list_changed', 409, lambda: s.subscribed('u', cursor=cursor, **change))
    error('list_changed', 409, lambda: s.subscribed('other-user', cursor=cursor))


def test_cursor_binds_relevant_identity_and_preferences(app):
    insert(app, 'a'); insert(app, 'b')
    cursor = service(app).subscribed('u', limit=1)['next_cursor']
    for identity in [IDENTITY | {'grade': 2}, IDENTITY | {'admission_year': 2024}]:
        error('list_changed', 409, lambda: service(app, profile=identity).subscribed('u', cursor=cursor))
    error('list_changed', 409, lambda: service(app, answers={'q2':['q2_6']}).subscribed('u', cursor=cursor))
    assert service(app, answers={'q2':['q2_6','q2_1'], 'q3':['q3_1']}).subscribed('u', cursor=cursor)['items']


@pytest.mark.parametrize('cursor', ['', 'junk', 'e30.e30', '😀'])
def test_invalid_cursor_returns_422(app, cursor):
    error('invalid_cursor', 422, lambda: service(app).subscribed('u', cursor=cursor))


def test_signature_config_injection_random_fallback_and_tampering(app, monkeypatch):
    insert(app, 'a'); insert(app, 'b')
    monkeypatch.delenv('CAMPUS_NOTICE_CURSOR_KEY', raising=False)
    s = service(app, key=None)
    cursor = s.subscribed('u', limit=1)['next_cursor']
    assert service(app, key=None).subscribed('u', cursor=cursor)['items']
    error('invalid_cursor', 422, lambda: service(app, key=b'another-key').subscribed('u', cursor=cursor))
    monkeypatch.setenv('CAMPUS_NOTICE_CURSOR_KEY', 'configured-test-key')
    configured = service(app, key=None).subscribed('u', limit=1)['next_cursor']
    assert service(app, key=b'configured-test-key').subscribed('u', cursor=configured)['items']
    error('invalid_cursor', 422, lambda: s.subscribed('u', cursor=cursor[:-1]+'!'))


@pytest.mark.parametrize('params', [{'limit':0},{'limit':101},{'limit':True},{'category':'junk'},
                                  {'q4_match':False},{'q4_match':'true'},{'contest_badge':'junk'}])
def test_invalid_options(app, params):
    error('validation_error', 422, lambda: service(app).subscribed('u', **params))


def test_withdrawal_and_deadline_apply_between_pages(app):
    insert(app, 'a'); insert(app, 'b'); insert(app, 'c', closes_at=(NOW+timedelta(seconds=1)).isoformat())
    s = service(app)
    cursor = s.subscribed('u', limit=1)['next_cursor']
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('b','v1'))
        row.decision = row.decision | {'admission':'excluded', 'category':None, 'version':2}
    s.clock = lambda: NOW+timedelta(seconds=2)
    assert s.subscribed('u', cursor=cursor)['items'] == []


def test_pending_at_boundary_not_inserted_later_and_updated_sort_key_stays_stable(app):
    insert(app, 'a'); insert(app, 'b', published='2026-11-27')
    insert(app, 'pending', processed=NOW+timedelta(seconds=1))
    s = service(app)
    cursor = s.subscribed('u', limit=1)['next_cursor']
    with app.state.session_factory.begin() as db:
        notice = db.get(Notice, 'b')
        old = db.get(NoticeVersion, ('b','v1'))
        doc = old.document | {'content_version':'v2', 'payload':old.document['payload'] | {'published_at':'2026-11-29'}}
        db.add(NoticeVersion(notice_id='b', content_version='v2', raw=doc, document=doc,
                             created_at=NOW.timestamp()+1, processed_at=NOW.timestamp()+1))
        db.flush()
        before = db.get(DecisionRow, ('b','v1'))
        db.add(DecisionRow(notice_id='b', content_version='v2', decision=before.decision | {'content_version':'v2'},
                           topic=[], method='rules', corrected=True))
        notice.current_version = notice.latest_version = 'v2'
    s.clock = lambda: NOW+timedelta(seconds=2)
    page = s.subscribed('u', cursor=cursor)
    assert [(r['notice_id'], r['content_version']) for r in page['items']] == [('b','v2')]


def test_module7_policy_changes_live_badge_and_filter_intersection(app):
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from test_subscription_contests import policy
    insert(app, 'contest', category='competition', contest_id='C01', contest_policy='unverified')
    with app.state.session_factory.begin() as db:
        version = db.get(NoticeVersion, ('contest', 'v1'))
        version.document = version.document | {'payload': version.document['payload'] | {
            'title':'2026年全国大学生数学建模竞赛报名'}}
    s = service(app, answers={'q2':['q2_1'], 'q4':['q4_2']})
    item = s.subscribed('u')['items'][0]
    assert item['q4_match'] is True
    assert item['contest_badge']['status'] == 'unverified'
    assert s.subscribed('u', q4_match=True, contest_badge='confirmed')['items'] == []
    decisions = DecisionStore(app.state.session_factory)
    decisions.set_policy(policy() | {'expected_version':0}, actor='maintainer', now=NOW)
    assert s.subscribed('u', q4_match=True, contest_badge='confirmed')['items'][0]['notice_id'] == 'contest'
    decisions.set_policy(policy(policy_status='unverified') | {'expected_version':1}, actor='maintainer', now=NOW)
    assert s.subscribed('u', q4_match=True, contest_badge='confirmed')['items'] == []
    assert s.subscribed('u', q4_match=True, contest_badge='unverified')['items']


def test_strict_identity_gate_defers_unknown_cohort_but_app_allows_it():
    from campus_backend.subscriptions.service import subscription_eligible
    decision = dict(admission='eligible', category='daily', open_state='open', closes_at=None,
                    audience=[dict(school_id='csu',college_ids=[],major_ids=[],grades=[],admission_years=[2024])])
    identity = IDENTITY | {'notice_categories':['daily']}
    payload = {'source_id': SCHOOL_SOURCE}
    assert subscription_eligible(decision, identity, payload, NOW)
    assert not subscription_eligible(decision, identity, payload, NOW, strict=True)
    assert subscription_eligible(decision, identity | {'admission_year':2024}, payload, NOW, strict=True)
    assert not subscription_eligible(decision, identity | {'admission_year':2024}, payload, NOW, strict=True, updating=True)


def test_available_old_version_remains_readable_while_latest_pending(app):
    insert(app, 'old')
    with app.state.session_factory.begin() as db:
        db.get(Notice, 'old').latest_version = 'v2'
    assert service(app).subscribed('u')['items'][0]['content_version'] == 'v1'


def test_real_profile_questionnaire_and_collector_feed_reach_service(app, client, db):
    from test_questionnaire import account, save, body
    from test_notice_api import seed_notice
    from campus_backend.providers import get_subscription_service
    auth = account(client)
    response = save(client, auth, body(answers={'q2':['q2_1']}))
    assert response.status_code == 200
    seed_notice(app)
    request = SimpleNamespace(app=app)
    subscription = get_subscription_service(request, db)
    user_id = client.get('/v1/auth/session').json()['user']['id']
    items = subscription.subscribed(user_id)['items']
    assert items[0]['notice_id'] == 'test-notice'
    assert items[0]['category'] == 'competition'
    assert items[0]['open_state'] in ('open', 'unknown')


@pytest.mark.parametrize('change_date', [False, True])
def test_reprocessing_same_version_does_not_lose_page_member(app, change_date):
    from test_notice_api import seed_notice
    from campus_backend.classification.service import analyze_document
    store = seed_notice(app, notice_id='a')
    seed_notice(app, notice_id='b')
    before = app.state.clock()
    s = service(app, clock=lambda: before+timedelta(seconds=1))
    cursor = s.subscribed('u', limit=1)['next_cursor']
    document = store.get('b')['document']
    if change_date:
        document['payload']['published_at'] = '2026-10-31'
    after = before+timedelta(seconds=2)
    assert store.publish(document, analyze_document(document, now=after), after)
    s.clock = lambda: after
    assert [row['notice_id'] for row in s.subscribed('u', cursor=cursor)['items']] == ['b']


def test_pending_publish_backdated_to_before_first_page_cannot_join_later(app):
    from test_notice_api import seed_notice
    from campus_backend.core.artifacts import make_artifact
    from campus_backend.classification.service import analyze_document
    store = seed_notice(app, notice_id='a')
    seed_notice(app, notice_id='c')
    before = app.state.clock()
    template = store.get('a')['document']
    pending = make_artifact('document', 'b', 'v1', template['payload'], now=before)
    store.save_raw(make_artifact('raw','b','v1',template['payload'],now=before), before)
    s = service(app, clock=lambda: before+timedelta(seconds=1))
    cursor = s.subscribed('u', limit=1)['next_cursor']
    # publish receives the job's earlier timestamp after its inference finishes.
    assert store.publish(pending, analyze_document(pending, now=before), before)
    assert [row['notice_id'] for row in s.subscribed('u', cursor=cursor)['items']] == ['c']
    assert [row['notice_id'] for row in s.subscribed('u')['items']] == ['a','b','c']


def test_partial_unknown_identity_preserves_explicit_college_exclusion(app):
    insert(app, 'restricted')
    with app.state.session_factory.begin() as db:
        db.get(DecisionRow, ('restricted', 'v1')).corrected = False
        version = db.get(NoticeVersion, ('restricted','v1'))
        version.document = version.document | {'payload': version.document['payload'] | {
            'content':'面向计算机学院本科生。仅限2024届毕业生。'}}
    assert service(app).subscribed('u')['items']
    assert service(app, profile=IDENTITY | {'college_id':'other'}).subscribed('u')['items'] == []


def test_process_key_rotation_invalidates_old_development_cursor(app, monkeypatch):
    import secrets
    import campus_backend.subscriptions.cursor as cursor_module
    monkeypatch.delenv('CAMPUS_NOTICE_CURSOR_KEY', raising=False)
    insert(app, 'a'); insert(app, 'b')
    cursor = service(app, key=None).subscribed('u', limit=1)['next_cursor']
    monkeypatch.setattr(cursor_module, '_PROCESS_KEY', secrets.token_bytes(32))
    error('invalid_cursor', 422, lambda: service(app, key=None).subscribed('u', cursor=cursor))


@pytest.mark.parametrize('snapshot', [None, [[3,2]], [[True,3]], [[1,2],[2,3]]])
def test_authenticated_but_malformed_snapshot_is_invalid_cursor(app, snapshot):
    from campus_backend.subscriptions.cursor import CursorCodec
    codec = CursorCodec(b'test-only-injected-key')
    malformed = codec.encode(query='0'*64, boundary=NOW.timestamp(), last=[0,0,'a'], snapshot=snapshot)
    error('invalid_cursor', 422, lambda: service(app).subscribed('u', cursor=malformed))
