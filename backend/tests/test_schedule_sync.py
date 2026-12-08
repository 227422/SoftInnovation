"""Stored collector documents → verified extraction → personalized GET contracts."""
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import event

from campus_backend.notice_decisions import cascade
from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notices.persistence.models import Notice, NoticeVersion
from test_questionnaire import account
from test_schedule_api import BASE, NOW
from test_subscriptions import insert


@pytest.fixture
def isolated_llm(monkeypatch, tmp_path):
    monkeypatch.setattr(cascade, 'PROJECT_ENV', tmp_path/'absent.env')
    for name in cascade.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('CSU_LLM_BASE_URL', 'https://api.chat.csu.edu.cn/v1')
    monkeypatch.setenv('CSU_LLM_API_KEY', 'fixture-only')
    monkeypatch.setenv('CSU_LLM_MODEL', 'fixture-model')


def document(app, *, key='joint', contest_id=None, source_id=None, title='2026年中国大学生服务外包大赛报名通知',
             content='A类报名截止2026年12月15日23:00。B类报名截止2026年12月20日23:00。'):
    insert(app, key, category='competition', contest_id=contest_id, source_id=source_id, published='2026-12-01')
    with app.state.session_factory.begin() as db:
        row = db.get(NoticeVersion, (key, 'v1'))
        row.document = row.document | {'payload': row.document['payload'] | {
            'title': title, 'content': content, 'source_name': '计算机学院',
            'source_url': 'https://cse.csu.edu.cn/info/1040/test.htm'}}


def transport_nodes(nodes, calls):
    def handler(request):
        calls.append(request.url)
        return httpx.Response(200, json={'choices': [{'index': 0, 'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': json.dumps({'nodes': nodes}, ensure_ascii=False)}}]})
    return httpx.MockTransport(handler)


def test_null_decision_joint_announcement_syncs_two_contests_and_is_idempotent(app, client, isolated_llm):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    document(app)
    nodes = [dict(stage='报名截止', stage_type='registration', start_at=None,
        end_at=f'2026-12-{day}T23:00:00+08:00', precision='minute', passage_index=1,
        verbatim_quote=f'{track}类报名截止2026年12月{day}日23:00') for track, day in [('A',15),('B',20)]]
    calls = []
    repo = ScheduleRepository(app.state.session_factory)
    result = sync_schedule(repo, now=NOW, transport=transport_nodes(nodes, calls))
    assert result['synced'] == 1
    assert len(calls) == 1
    a, b = client.get(BASE+'/C10').json(), client.get(BASE+'/C11').json()
    assert (a['flame_level'], b['flame_level']) == ('intense','medium')
    assert a['next_deadline_at'] == '2026-12-15T23:00:00+08:00'
    assert b['next_deadline_at'] == '2026-12-20T23:00:00+08:00'
    assert a['related_notice_count'] == b['related_notice_count'] == 1
    assert a['latest_notice_id'] == b['latest_notice_id'] == 'joint'
    assert client.get('/v2/me/notices/joint').status_code == 200
    assert sync_schedule(repo, now=NOW, transport=transport_nodes(nodes, calls))['scanned'] == 0
    assert len(calls) == 1
    with app.state.session_factory() as db:
        assert db.get(DecisionRow, ('joint','v1')).decision['contest_id'] is None


def test_changed_source_hides_old_evidence_until_new_version_syncs(app, client, isolated_llm):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    document(app, key='changing', contest_id='A08', title='2026年中南大学大学生软件创新大赛报名',
             content='报名截止2026年12月15日23:00')
    nodes = [dict(stage='报名截止', stage_type='registration', start_at=None,
        end_at='2026-12-15T23:00:00+08:00', precision='minute', passage_index=1,
        verbatim_quote='报名截止2026年12月15日23:00')]
    repo = ScheduleRepository(app.state.session_factory)
    assert sync_schedule(repo, now=NOW, transport=transport_nodes(nodes, []))['synced'] == 1
    assert client.get(BASE+'/A08').json()['flame_level'] == 'intense'
    with app.state.session_factory.begin() as db:
        notice = db.get(Notice, 'changing')
        prior = db.get(NoticeVersion, ('changing','v1'))
        row = db.get(DecisionRow, ('changing','v1'))
        updated = prior.document | {'content_version': 'v2', 'payload': prior.document['payload'] | {'content': '报名安排待后续通知'}}
        db.add(NoticeVersion(notice_id='changing', content_version='v2', raw=updated,
            document=updated, created_at=NOW.timestamp(), processed_at=NOW.timestamp()))
        db.flush()
        db.add(DecisionRow(notice_id='changing', content_version='v2', decision=row.decision | {'content_version':'v2'},
                           topic=[], method='rules', corrected=True))
        notice.current_version = notice.latest_version = 'v2'
    assert client.get(BASE+'/A08').json()['flame_level'] == 'none'
    assert client.get(BASE+'/A08').json()['live_nodes'] == []


def test_no_configuration_falls_back_to_regex_then_historical(app, client, monkeypatch, isolated_llm):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    monkeypatch.delenv('CSU_LLM_API_KEY')
    document(app, key='regex', contest_id='A08', title='2026年中南大学大学生软件创新大赛报名',
             content='本科生报名截止2026年12月15日23:00')
    assert sync_schedule(ScheduleRepository(app.state.session_factory), now=NOW)['synced'] == 1
    item = client.get(BASE+'/A08').json()
    assert item['schedule_source'] == 'live_regex'
    assert item['next_deadline_at'] == '2026-12-15T23:00:00+08:00'
    app.state.clock = lambda: NOW+timedelta(days=20)
    item = client.get(BASE+'/A08').json()
    assert item['schedule_source'] == 'historical_baseline'
    assert item['flame_level'] == 'none'


def test_schedule_uses_one_grouped_post_count_query(app, client):
    account(client)
    queries = []
    def record(connection, cursor, statement, parameters, context, executemany):
        if 'community_posts' in statement:
            queries.append(statement)
    event.listen(app.state.engine, 'before_cursor_execute', record)
    try:
        assert client.get(BASE).status_code == 200
    finally:
        event.remove(app.state.engine, 'before_cursor_execute', record)
    assert len(queries) == 1
    assert 'GROUP BY' in queries[0]


def test_schedule_cli_is_registered_and_reports_incremental_result(tmp_path, monkeypatch, capsys):
    from campus_backend.cli import main
    from campus_backend.core.config import Settings
    from campus_backend.database import initialize_database
    url = f'sqlite:///{tmp_path / "cli.db"}'
    initialize_database(Settings(database_url=url), seed=False)
    monkeypatch.setenv('CAMPUS_DATABASE_URL', url)
    assert main(['schedule-sync','--limit','5']) == 0
    assert json.loads(capsys.readouterr().out) == {'scanned':0,'synced':0,'failed':0,'skipped':0}


def test_new_explicit_regex_deadline_replaces_obsolete_llm_from_same_notice(app, client, isolated_llm):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    key = 'deadline-update'
    quote = '学生报名截止2026年12月15日23:00'
    document(app, key=key, contest_id='C01', title='全国大学生数学建模竞赛报名', content=quote)
    repo = ScheduleRepository(app.state.session_factory)
    node = dict(stage='报名截止', stage_type='registration', start_at=None,
        end_at='2026-12-15T23:00:00+08:00', precision='minute', passage_index=1, verbatim_quote=quote)
    assert sync_schedule(repo, now=NOW, transport=transport_nodes([node], []))['synced'] == 1
    assert client.get(BASE+'/C01').json()['schedule_source'] == 'live_llm'
    with app.state.session_factory.begin() as db:
        notice = db.get(Notice, key)
        old = db.get(NoticeVersion, (key, 'v1')).document
        new = old | {'content_version': 'v2', 'payload': old['payload'] | {'content': quote.replace('15日', '20日')}}
        db.add(NoticeVersion(notice_id=key, content_version='v2', raw=new, document=new,
                             created_at=NOW.timestamp(), processed_at=NOW.timestamp()))
        db.flush()
        prior = db.get(DecisionRow, (key, 'v1')).decision
        db.add(DecisionRow(notice_id=key, content_version='v2', decision=prior | {'content_version':'v2'},
                           topic=[], method='rules', corrected=True))
        notice.current_version = notice.latest_version = 'v2'
    assert sync_schedule(repo, now=NOW, transport=transport_nodes([], []))['synced'] == 1
    item = client.get(BASE+'/C01').json()
    assert (item['schedule_source'], item['next_deadline_at']) == ('live_regex', '2026-12-20T23:00:00+08:00')
    assert sync_schedule(repo, now=NOW, transport=transport_nodes([], []))['scanned'] == 0


def test_corrected_contest_immediately_revokes_old_nodes_and_resyncs_same_content(app, client, isolated_llm):
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    key = 'correction'
    document(app, key=key, contest_id='C01', title='竞赛报名通知', content='学生报名截止2026年12月15日23:00')
    repo = ScheduleRepository(app.state.session_factory)
    old_context = repo.candidates(now=NOW)[0]
    assert sync_schedule(repo, now=NOW, transport=transport_nodes([], []))['synced'] == 1
    assert client.get(BASE+'/C01').json()['related_notice_count'] == 1
    replacement = {k: v for k, v in old_context['decision'].items() if k != 'version'}
    replacement.update(contest_id='C19', contest_policy='unverified')
    DecisionStore(app.state.session_factory).correct(dict(notice_id=key, content_version='v1', replacement=replacement,
        expected_version=1, reason='更正赛事'), actor='maintainer', now=NOW)
    old_item = client.get(BASE+'/C01').json()
    assert (old_item['related_notice_count'], old_item['live_nodes']) == (0, [])
    assert repo.claim(old_context, now=NOW) is None
    (new_context,) = repo.candidates(now=NOW)
    claim = repo.claim(new_context, now=NOW)
    assert claim and client.get(BASE+'/C01').json()['live_nodes'] == []
    assert repo.finish(claim, [], now=NOW) is False
    assert client.get(BASE+'/C01').json()['live_nodes'] == []
    assert sync_schedule(repo, now=NOW+timedelta(hours=7), transport=transport_nodes([], []))['synced'] == 1
    assert client.get(BASE+'/C01').json()['related_notice_count'] == 0
    assert client.get(BASE+'/C19').json()['next_deadline_at'] == '2026-12-15T23:00:00+08:00'
    assert repo.candidates(now=NOW+timedelta(days=1)) == []


def test_due_retries_do_not_starve_unattempted_notices_at_limit_one(app, isolated_llm):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    document(app, key='newer', title='全国大学生数学建模竞赛介绍', content='参赛者须知', contest_id='C01')
    document(app, key='older', title='全国大学生数学建模竞赛报名', content='学生报名截止2026年12月15日23:00',
             contest_id='C01')
    with app.state.session_factory.begin() as db:
        db.get(NoticeVersion, ('newer', 'v1')).processed_at = NOW.timestamp()
    repo = ScheduleRepository(app.state.session_factory)
    run = lambda hours: sync_schedule(repo, now=NOW+timedelta(hours=hours), limit=1, transport=transport_nodes([], []))
    assert run(0)['failed'] == 1
    assert run(6)['synced'] == 1
    assert run(12)['failed'] == 1


@pytest.mark.parametrize('change', ['excluded', 'daily', 'invisible'])
def test_verified_official_deadline_survives_withdrawn_or_invisible_campus_winner(app, client, isolated_llm, change):
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    account(client)
    app.state.clock = lambda: NOW
    repo = ScheduleRepository(app.state.session_factory)
    calls = []
    for key, source, day in [('official', 'contest-official-mcm', 20), ('campus', None, 15)]:
        quote = f'学生报名截止2026年12月{day}日23:00'
        document(app, key=key, contest_id='C01', source_id=source, title='全国大学生数学建模竞赛报名', content=quote)
        node = dict(stage='报名截止', stage_type='registration', start_at=None,
            end_at=f'2026-12-{day}T23:00:00+08:00', precision='minute', passage_index=1, verbatim_quote=quote)
        assert sync_schedule(repo, now=NOW, transport=transport_nodes([node], calls))['synced'] == 1
    assert client.get(BASE+'/C01').json()['live_nodes'][0]['source_notice_id'] == 'campus'
    with app.state.session_factory() as db:
        replacement = dict(db.get(DecisionRow, ('campus', 'v1')).decision)
    del replacement['version']
    if change == 'invisible':
        replacement.update(audience=[], contest_policy='unverified')
    else:
        replacement.update(admission='excluded' if change == 'excluded' else 'eligible',
                           category=None if change == 'excluded' else 'daily',
                           contest_policy='not_applicable', contest_id=None)
    DecisionStore(app.state.session_factory).correct(dict(notice_id='campus', content_version='v1',
        expected_version=1, reason='人工更正适用范围', replacement=replacement), actor='maintainer', now=NOW)
    for immediate in (True, False):
        if not immediate:
            result = sync_schedule(repo, now=NOW, transport=transport_nodes([node], calls))
            assert result['scanned'] == (1 if change == 'invisible' else 0)
        data = client.get(BASE+'/C01').json()
        assert (data['next_deadline_at'], data['schedule_source'], data['latest_notice_id']) == (
            '2026-12-20T23:00:00+08:00', 'live_llm', 'official')
        assert [n['source_notice_id'] for n in data['live_nodes']] == ['official']
        assert [n['notice_id'] for n in data['related_notices']] == ['official']
    (global_winner,) = repo.snapshot()['nodes']
    assert global_winner['source_notice_id'] == ('campus' if change == 'invisible' else 'official')
    assert len(calls) == (3 if change == 'invisible' else 2)
