"""Schedule contracts through real accounts, persistent notices and HTTP routes."""
from datetime import datetime, timedelta, timezone

import pytest

from test_profile import account
from test_questionnaire import account as complete_account, body, save
from test_subscriptions import insert, OWN_SOURCE

NOW = datetime(2026, 12, 8, 5, tzinfo=timezone.utc)
BASE = '/v2/me/schedule'
FIELDS = {'contest_id', 'name', 'short_name', 'categories', 'stars', 'tier', 'user_note',
          'overview', 'policy', 'registration_and_team', 'schedule_source', 'edition_label',
          'flame_level', 'next_deadline_at', 'next_deadline_label', 'days_until_deadline',
          'primary_anchor_month', 'past_period_summary', 'key_nodes_summary', 'live_nodes',
          'typical_spans', 'homepage_url', 'notice_board_url', 'qq_groups', 'tips',
          'related_notice_count', 'latest_notice_id', 'related_post_count'}


def test_schedule_authentication_and_historical_contract(app, client, monkeypatch):
    assert client.get(BASE).status_code == 401
    account(client)
    app.state.clock = lambda: NOW
    import httpx
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda *a, **k: pytest.fail('GET must not access network'))
    page = client.get(BASE)
    assert page.status_code == 200, page.text
    data = page.json()
    assert set(data) == {'as_of', 'user_preferences', 'categories_applied', 'urgent_items', 'items'}
    assert len(data['items']) == 37
    assert data['user_preferences'] == []
    assert set(data['categories_applied']) == {'benefit', 'professional', 'broad'}
    assert data['urgent_items'] == []
    for item in data['items']:
        assert set(item) == FIELDS
        assert item['schedule_source'] == 'historical_baseline'
        assert item['flame_level'] == 'none'
        assert item['live_nodes'] == []
        assert item['next_deadline_at'] is None
        assert set(item['policy']) == {'status', 'bonus_summary', 'disclaimer'}
    assert len(client.get(BASE, params={'starred_only': True}).json()['items']) == 16
    assert client.get(BASE+'/A15').status_code == 404


def test_schedule_q4_default_and_explicit_filter_do_not_save_answers(app, client):
    auth = complete_account(client)
    assert save(client, auth, body(answers={'q4': ['q4_1']})).status_code == 200
    before = client.get('/v2/me/questionnaire').json()
    page = client.get(BASE).json()
    assert page['user_preferences'] == ['benefit']
    assert page['categories_applied'] == ['benefit']
    assert all('benefit' in item['categories'] for item in page['items'])
    page = client.get(BASE, params={'categories': 'professional,broad'}).json()
    assert page['categories_applied'] == ['professional', 'broad']
    assert client.get('/v2/me/questionnaire').json() == before
    for invalid in ('unknown', 'benefit,unknown', ',benefit'):
        assert client.get(BASE, params={'categories': invalid}).status_code == 422
    assert client.get(BASE, params={'categories': ''}).json()['items'] == []


def test_detail_preserves_full_original_archive(app, client):
    account(client)
    from campus_backend.schedule.catalog import entries_by_id
    for contest_id in ('A09', 'N09', 'C19'):
        response = client.get(BASE+'/'+contest_id)
        assert response.status_code == 200, response.text
        value = response.json()
        assert set(value) == FIELDS | {'observed_history', 'related_notices', 'archive_guide'}
        master = entries_by_id()[contest_id]
        assert value['observed_history'] == master['schedule']['observed_history']
        assert value['archive_guide'] == master['archive_guide']
        assert value['flame_level'] == 'none'


def live_group(notice_id='live', contest='A08', *, deadline=None, rank=30, stage_type='registration'):
    return dict(contest_id=contest, edition_key='2026年第16届', edition_label='2026年第16届',
        track_key='default', data_source='live_llm', nodes=[dict(stage='报名截止',
        stage_type=stage_type, start_at=None, end_at=deadline or '2026-12-15T23:00:00+08:00',
        precision='minute', priority_rank=rank, source_origin='campus_official',
        source_notice_id=notice_id, source_url='https://example.org/'+notice_id,
        evidence_quote='请于2026年12月15日23:00前提交', published_at='2026-12-01',
        extracted_at=NOW.isoformat())])


def seed_live(app, key='live', *, audience=None):
    from campus_backend.schedule.repository import ScheduleRepository
    insert(app, key, source_id=OWN_SOURCE, category='competition', contest_id='A08',
           admission='eligible', audience=audience, published='2026-12-01')
    repo = ScheduleRepository(app.state.session_factory)
    repo.merge([live_group(key)], now=NOW)
    return repo


def test_live_visibility_deadlines_archive_transition_and_community_count(app, client):
    from test_community_api import student, post
    app.state.clock = lambda: NOW
    auth = student(client)
    seed_live(app)
    post(client, auth, contest_id='A08')
    response = client.get(BASE+'/A08')
    assert response.status_code == 200, response.text
    item = response.json()
    assert item['schedule_source'] == 'live_llm'
    assert item['flame_level'] == 'intense'
    assert item['days_until_deadline'] == 7
    assert item['next_deadline_at'] == '2026-12-15T23:00:00+08:00'
    assert item['primary_anchor_month'] == 12
    assert item['related_post_count'] == 1
    assert item['related_notice_count'] == 1
    assert item['latest_notice_id'] == 'live'
    assert set(item['related_notices'][0]) == {'notice_id','title','published_at','source_name','source_url'}
    assert set(item['live_nodes'][0]) == {'stage','stage_type','track_key','start_at','end_at',
        'is_active','days_left','source_origin','source_notice_id','evidence_quote'}
    assert client.get(BASE).json()['urgent_items'] == ['A08']
    app.state.clock = lambda: NOW + timedelta(days=20)
    expired = client.get(BASE+'/A08').json()
    assert expired['schedule_source'] == 'historical_baseline'
    assert expired['flame_level'] == 'none'
    assert expired['live_nodes'] == []


def test_invisible_or_withdrawn_notice_cannot_leak_schedule_evidence(app, client):
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    complete_account(client)
    app.state.clock = lambda: NOW
    seed_live(app)
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('live','v1'))
        row.decision = row.decision | {'admission': 'excluded', 'category': None}
    item = client.get(BASE+'/A08').json()
    assert item['flame_level'] == 'none'
    assert item['live_nodes'] == []
    assert item['related_notices'] == []
    assert item['related_notice_count'] == 0


@pytest.mark.parametrize('days,source,want', [(0,'live_llm','intense'), (7,'live_llm','intense'),
    (8,'live_llm','medium'), (21,'live_regex','medium'), (22,'live_llm','mild'),
    (-1,'live_llm','none'), (3,'historical_baseline','none')])
def test_flame_calendar_day_boundaries(days, source, want):
    from campus_backend.schedule.flame import flame_level
    end = NOW + timedelta(days=days)
    assert flame_level(source, [{'start_at': None, 'end_at': end.isoformat()}], NOW) == want


def test_future_start_only_is_visible_without_deadline_or_flame(app, client):
    from campus_backend.schedule.repository import ScheduleRepository
    complete_account(client)
    app.state.clock = lambda: NOW
    insert(app, 'opening', category='competition', contest_id='A08')
    group = live_group('opening', stage_type='preliminary')
    start = '2026-12-19T14:00:00+08:00'
    group['nodes'][0].update(stage='初赛开赛', start_at=start, end_at=None, evidence_quote='初赛于12月19日14时开赛')
    ScheduleRepository(app.state.session_factory).merge([group], now=NOW)
    item = client.get(BASE+'/A08').json()
    assert (item['schedule_source'], item['primary_anchor_month'], item['edition_label']) == (
        'live_llm', 12, group['edition_label'])
    assert (item['next_deadline_at'], item['next_deadline_label'], item['flame_level']) == (None, None, 'none')
    assert [(n['start_at'], n['end_at'], n['days_left']) for n in item['live_nodes']] == [(start, None, None)]
    assert 'A08' not in client.get(BASE).json()['urgent_items']
    app.state.clock = lambda: datetime.fromisoformat(start) + timedelta(seconds=1)
    assert client.get(BASE+'/A08').json()['schedule_source'] == 'historical_baseline'
