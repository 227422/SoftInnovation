"""Replay a real contest website announcement through the collector and schedule API."""
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import httpx

from campus_backend.collection.http import PublicHTTPClient
from campus_backend.providers import build_collector
from campus_backend.schedule.repository import ScheduleRepository
from campus_backend.schedule.sync import sync_schedule
from campus_backend.sources.service import load_all_registries
from test_questionnaire import account
from test_schedule_api import BASE, NOW
from test_schedule_sync import isolated_llm, transport_nodes


def test_csp_official_notice_publishes_schedule_and_student_card(app, client, tmp_path, monkeypatch, isolated_llm):
    account(client)
    app.state.clock = lambda: NOW
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    monkeypatch.setenv('CAMPUS_PUBLISH_SINCE', '2026-11-01')
    settings = replace(app.state.settings, collector_data_dir=tmp_path/'collector')
    source = next(row for row in load_all_registries()['sources'] if row['source_id'] == 'contest-official-csp')
    samples = Path(__file__).parent/'fixtures'/'contest_official'
    notice_url = source['sample_urls'][0]
    responses = {source['url']: 'csp-list.html', notice_url: 'csp-notice.html'}

    def fetch_fixture(request):
        return httpx.Response(200, text=(samples/responses[str(request.url)]).read_text(encoding='utf-8'))

    http = PublicHTTPClient(transport=httpx.MockTransport(fetch_fixture))
    worker, engine = build_collector(settings, clock=lambda: NOW, http=http)
    try:
        worker.sources.sync([source], NOW)
        assert worker.tick(max_jobs=4) == {'scheduled': 1, 'processed': 3, 'failed': 0}
        publication, = worker.notices.list()
    finally:
        http.close()
        engine.dispose()

    assert publication['current_version'] == publication['latest_version']
    decision = publication['decision']
    assert (decision['admission'], decision['category'], decision['contest_id']) == ('eligible', 'competition', 'A16')
    assert not publication['corrected']

    nodes = [
        dict(stage='报名时间', stage_type='registration', start_at='2026-11-16T09:00:00+08:00',
             end_at='2026-12-06T23:59:00+08:00', precision='minute', passage_index=1,
             verbatim_quote='报名时间：2026年11月16日 9:00 - 2026年12月6日 23:59'),
        dict(stage='考试时间', stage_type='exam', start_at='2026-12-13T13:30:00+08:00',
             end_at='2026-12-13T17:30:00+08:00', precision='minute', passage_index=1,
             verbatim_quote='考试时间：2026年12月13日（周日） 13:30 - 17:30'),
    ]
    calls = []
    repo = ScheduleRepository(app.state.session_factory)
    response = sync_schedule(repo, now=NOW, transport=transport_nodes(nodes, calls))
    assert response == {'scanned': 1, 'synced': 1, 'failed': 0, 'skipped': 0}
    assert len(calls) == 1

    result = client.get(BASE+'/A16')
    assert result.status_code == 200, result.text
    schedule = result.json()
    assert schedule['schedule_source'] == 'live_llm'
    assert schedule['flame_level'] == 'intense'
    assert schedule['next_deadline_at'] == '2026-12-13T17:30:00+08:00'
    assert schedule['days_until_deadline'] == 5
    registration, exam = schedule['live_nodes']
    for node, expected in zip((registration, exam), nodes, strict=True):
        assert node['source_origin'] == 'contest_official'
        assert node['source_notice_id'] == publication['notice_id']
        assert node['evidence_quote'] == expected['verbatim_quote']
        assert (node['stage_type'], node['start_at'], node['end_at']) == (
            expected['stage_type'], expected['start_at'], expected['end_at'])
        assert not node['is_active']
    assert client.get(BASE).json()['urgent_items'] == ['A16']

    label = '赛事官网 · CCF CSP 软件能力认证'
    related, = schedule['related_notices']
    assert (related['notice_id'], related['source_name'], related['source_url']) == (publication['notice_id'], label, notice_url)
    response = client.get('/v2/me/notices/'+publication['notice_id'])
    assert response.status_code == 200, response.text
    assert (response.json()['category'], response.json()['source_name']) == ('competition', label)

    app.state.clock = lambda: datetime(2026, 12, 13, 6, tzinfo=timezone.utc)
    exam_in_progress = client.get(BASE+'/A16').json()['live_nodes'][1]
    assert exam_in_progress['stage_type'] == 'exam'
    assert exam_in_progress['is_active']
