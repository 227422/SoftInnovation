"""Target-state read writes have no optimistic version or replay key."""
import pytest
from fastapi.testclient import TestClient
from test_notice_v2_api import setup, notice, BASE, follow
from test_profile import account as empty_account, PASSWORD
from campus_backend.notice_decisions.persistence.models import DecisionRow


def write(client, auth, value, key='n'):
    return client.put(BASE+f'/{key}/read', json={'read':value}, headers={'X-CSRF-Token':auth['csrf_token']})


def test_read_target_idempotence_follow_independence_and_relogin(app, client):
    auth = setup(app, client, complete=False)
    notice(app)
    assert follow(client, auth, 'n').status_code == 200
    for value in [False, True, True, False, False, True]:
        response = write(client, auth, value)
        assert response.status_code == 200, response.text
        assert response.json() == {'notice_id':'n', 'read':value}
        card = client.get(BASE+'/n').json()
        assert card['read'] is value
        assert (card['starred'],card['follow_version']) == (True,1)
        assert 'read_version' not in card
        assert client.get(BASE,params={'view':'browse'}).json()['items'][0]['read'] is value
    with TestClient(app) as other:
        empty_account(other, 'other@example.com')
        assert other.get(BASE+'/n').json()['read'] is False
        assert write(other, other.get('/v1/auth/session').json(), True).status_code == 200
        assert write(other, other.get('/v1/auth/session').json(), False).status_code == 200
    with TestClient(app) as relogged:
        assert relogged.post('/v1/auth/login',json={'email':'profile@example.com','password':PASSWORD}).status_code == 200
        assert relogged.get(BASE+'/n').json()['read'] is True
        assert follow(relogged, relogged.get('/v1/auth/session').json(), 'n', False, 1).status_code == 200
        assert relogged.get(BASE+'/n').json()['read'] is True
        assert relogged.get(BASE,params={'view':'following'}).json()['items'] == []


@pytest.mark.parametrize('payload', [{}, {'read':'true'}, {'read':1}, {'read':None},
    {'read':True,'expected_version':0}, {'read':True,'read_version':0}, {'read':True,'user_id':'other'}])
def test_read_strict_payload(app, client, payload):
    auth = setup(app, client, complete=False)
    notice(app)
    response = client.put(BASE+'/n/read',json=payload,headers={'X-CSRF-Token':auth['csrf_token']})
    assert response.status_code == 422
    assert client.get(BASE+'/n').json()['read'] is False


def test_read_auth_csrf_and_visibility(app, client):
    assert client.put(BASE+'/n/read',json={'read':True}).status_code == 401
    auth = setup(app, client, complete=False)
    notice(app)
    assert client.put(BASE+'/n/read',json={'read':True}).status_code == 403
    assert write(client, auth, True, 'missing').status_code == 404
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('n','v1'))
        row.decision = row.decision | {'admission':'excluded','category':None,'version':2}
    assert write(client, auth, True).status_code == 404
