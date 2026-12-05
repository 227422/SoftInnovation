"""Regressions for public attachments and state changes at module boundaries."""
import pytest
from campus_backend.follows.persistence.models import NoticeFollow
from campus_backend.follows.persistence.repository import SQLAlchemyFollowStore
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notices.persistence.models import NoticeVersion
from campus_backend.notices.v2_service import NoticeReader
from campus_backend.subscriptions.service import SubscriptionService
from test_notice_v2_api import setup, notice, follow, ids, BASE
from test_subscriptions import NOW


@pytest.mark.parametrize('url,error', [
    ('http://localhost/f.pdf', None), ('http://printer.local/f.pdf', None),
    ('http://127.0.0.1/f.pdf', None), ('http://10.0.0.1/f.pdf', None),
    ('http://[::1]/f.pdf', None), ('https://example.org:bad/f.pdf', None),
    ('https://example.org/f.pdf', {'code':'blocked_url','message':'非公开来源'}),
])
def test_detail_omits_nonpublic_and_collector_blocked_attachments(app, client, url, error):
    setup(app, client)
    notice(app)
    with app.state.session_factory.begin() as db:
        row = db.get(NoticeVersion, ('n','v1'))
        row.document = row.document | {'payload':row.document['payload'] | {'assets':[
            dict(filename='private.pdf',url=url,role='attachment',status='failed',error=error),
            dict(filename='public.pdf',url='https://example.org/public.pdf',role='attachment',status='failed',error={'code':'network_error'})]}}
    assert client.get(BASE+'/n').json()['assets'] == [dict(filename='public.pdf',url='https://example.org/public.pdf',status='unavailable')]


@pytest.mark.parametrize('version', ['v1','v2'])
def test_following_filter_and_cards_use_one_follow_state_snapshot(app, client, monkeypatch, version):
    auth = setup(app, client)
    notice(app, 'a'); notice(app, 'b')
    follow(client, auth, 'a'); follow(client, auth, 'b')
    user = client.get('/v1/auth/session').json()['user']['id']
    def cancel():
        with app.state.session_factory() as db:
            SQLAlchemyFollowStore(db).set(user, 'a', False, 1, NOW.timestamp())
    if version == 'v2':
        original = NoticeReader.cards
        def cards(self, *args, **kwargs):
            cancel()
            return original(self, *args, **kwargs)
        monkeypatch.setattr(NoticeReader, 'cards', cards)
        page = client.get(BASE,params={'view':'following','limit':1})
        assert ids(page) == ['a']
        assert (page.json()['items'][0]['starred'], page.json()['items'][0]['follow_version']) == (True,1)
    else:
        import campus_backend.follows.router as router
        original = router.list_notices
        def listed(*args, **kwargs):
            result = original(*args, **kwargs)
            cancel()
            return result
        monkeypatch.setattr(router, 'list_notices', listed)
        page = client.get('/v1/me/follows',params={'limit':1})
        assert ids(page) == ['a']
        state = page.json()['items'][0]['follow']
        assert (state['starred'],state['version']) == (True,1)


def exclude(app, key):
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow,(key,'v1'))
        row.decision = row.decision | {'admission':'excluded','category':None,'version':2}


def test_follow_rechecks_visibility_after_obtaining_write_transaction(app, client, monkeypatch):
    auth = setup(app, client)
    notice(app)
    original = SQLAlchemyFollowStore.set
    def before_lock(self, *args, **kwargs):
        exclude(app, 'n')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(SQLAlchemyFollowStore, 'set', before_lock)
    assert follow(client, auth, 'n').status_code == 404
    user = client.get('/v1/auth/session').json()['user']['id']
    with app.state.session_factory() as db:
        assert db.get(NoticeFollow,(user,'n')) is None


def test_subscription_reselection_keeps_original_first_page_membership(app, client, monkeypatch):
    setup(app, client)
    notice(app, 'a'); notice(app, 'b'); notice(app, 'c')
    original = SubscriptionService.subscribed
    changed = False
    def handoff(self, *args, **kwargs):
        nonlocal changed
        page = original(self, *args, **kwargs)
        if not changed:
            changed = True
            exclude(app, 'a')
            # A committed arrival may carry the collector job's earlier timestamp.
            notice(app, 'new', published='2026-11-29')
        return page
    monkeypatch.setattr(SubscriptionService, 'subscribed', handoff)
    page = client.get(BASE,params={'limit':1})
    assert ids(page) == ['b']
    assert ids(client.get(BASE,params={'cursor':page.json()['next_cursor']})) == ['c']
    assert ids(client.get(BASE)) == ['new','b','c']
