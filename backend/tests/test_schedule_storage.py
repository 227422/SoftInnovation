"""Priority merge, durable synchronization and reversible migration boundaries."""
from datetime import timedelta

from test_schedule_api import NOW, live_group
from test_subscriptions import insert


def test_priority_and_newer_notice_update_only_matching_stage(app):
    from campus_backend.schedule.repository import ScheduleRepository
    repo = ScheduleRepository(app.state.session_factory)
    initial = live_group('campus')
    final = live_group('campus', stage_type='final', deadline='2027-01-20T12:00:00+08:00')
    repo.merge([initial, final], now=NOW)
    official = live_group('official', rank=20, deadline='2027-01-01T12:00:00+08:00')
    assert repo.merge([official], now=NOW) == 0
    delayed = live_group('extension', deadline='2026-12-20T23:00:00+08:00')
    delayed['nodes'][0]['published_at'] = '2026-12-05'
    assert repo.merge([delayed], now=NOW) == 1
    assert repo.merge([initial], now=NOW) == 0
    rows = repo.snapshot()['nodes']
    assert len(rows) == 2
    assert {n['stage_type']: n['source_notice_id'] for n in rows} == {
        'registration': 'extension', 'final': 'campus'}
    manual = live_group('manual', rank=40)
    manual['nodes'][0]['source_origin'] = 'manual_override'
    assert repo.merge([manual], now=NOW) == 1
    assert repo.merge([delayed], now=NOW) == 0


def test_same_year_csp_editions_and_tracks_do_not_overwrite(app):
    from campus_backend.schedule.repository import ScheduleRepository
    repo = ScheduleRepository(app.state.session_factory)
    groups = []
    for edition, track in [('第41次', 'default'), ('第44次', 'default'), ('第44次', 'campus')]:
        group = live_group(contest='A16')
        group.update(edition_key=edition, edition_label=edition, track_key=track)
        groups.append(group)
    assert repo.merge(groups, now=NOW) == 3
    assert len(repo.snapshot()['nodes']) == 3


def test_sync_success_is_durable_and_failure_retries_without_blocking(app):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    insert(app, 'one', category='competition', contest_id=None)
    insert(app, 'two', category='competition', contest_id='A08')
    repo = ScheduleRepository(app.state.session_factory)
    calls = []
    def extract(payload, decision, **kwargs):
        calls.append(decision['notice_id'])
        if decision['notice_id'] == 'one':
            raise TimeoutError('must never escape or appear in result')
        return [live_group('two')]
    result = sync_schedule(repo, now=NOW, extractor=extract)
    assert result['synced'] == 1
    assert result['failed'] == 1
    assert len(repo.snapshot()['nodes']) == 1
    sync_schedule(ScheduleRepository(app.state.session_factory), now=NOW, extractor=extract)
    assert calls.count('two') == 1
    assert calls.count('one') == 1
    sync_schedule(repo, now=NOW+timedelta(hours=7), extractor=extract)
    assert calls.count('one') == 2
    assert calls.count('two') == 1


def test_schedule_jobs_are_not_claimed_by_generic_collector(app):
    from campus_backend.collection.persistence.repository import SQLAlchemyJobStore
    from campus_backend.schedule.repository import ScheduleRepository
    insert(app, 'one', category='competition', contest_id='A08')
    repo = ScheduleRepository(app.state.session_factory)
    context = repo.candidates(now=NOW, limit=5)[0]
    assert repo.claim(context, now=NOW)
    assert SQLAlchemyJobStore(app.state.session_factory).claim(NOW+timedelta(hours=2)) is None


def test_expired_or_replaced_sync_lease_cannot_publish(app):
    from campus_backend.schedule.repository import ScheduleRepository
    insert(app, 'one', category='competition', contest_id='A08')
    repo = ScheduleRepository(app.state.session_factory)
    context = repo.candidates(now=NOW)[0]
    old = repo.claim(context, now=NOW)
    later = NOW+timedelta(hours=1)
    assert repo.finish(old, [live_group('one')], now=later) is False
    newer = repo.claim(context, now=later)
    assert newer is not None
    assert repo.finish(old, [live_group('one')], now=later) is False
    assert repo.finish(newer, [live_group('one')], now=later) is True


def test_each_sync_lease_starts_at_the_current_time(app):
    from campus_backend.schedule.repository import ScheduleRepository
    from campus_backend.schedule.sync import sync_schedule
    from campus_backend.collection.persistence.models import Job
    insert(app, 'one', category='competition', contest_id='A08')
    insert(app, 'two', category='competition', contest_id='A08')
    clock = [NOW]
    def extract(payload, decision, **kwargs):
        with app.state.session_factory() as db:
            job = db.get(Job, 'schedule:'+decision['notice_id']+':v1')
            assert job.lease_until == clock[0].timestamp()+900
        clock[0] += timedelta(minutes=4)
        return [live_group(decision['notice_id'])]
    result = sync_schedule(ScheduleRepository(app.state.session_factory), clock=lambda: clock[0], extractor=extract)
    assert result['synced'] == 2


def test_schedule_migration_roundtrip_and_schema(tmp_path):
    from alembic import command
    from sqlalchemy import inspect
    from campus_backend.database import migration_config
    from campus_backend.core.config import Settings
    from campus_backend.core.db import build_engine
    cfg = migration_config(Settings(database_url=f'sqlite:///{tmp_path / "migrate.db"}'))
    command.upgrade(cfg, '0012_community')
    engine = build_engine(cfg.get_main_option('sqlalchemy.url'))
    before = set(inspect(engine).get_table_names())
    command.upgrade(cfg, 'head')
    assert set(inspect(engine).get_table_names()) == before | {'contest_live_editions', 'contest_live_nodes'}
    command.downgrade(cfg, '0012_community')
    assert set(inspect(engine).get_table_names()) == before
    engine.dispose()


def test_replacing_obsolete_winner_reconsiders_other_valid_sources(app):
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    from campus_backend.schedule.repository import ScheduleRepository
    repo = ScheduleRepository(app.state.session_factory)
    insert(app, 'campus', category='competition', contest_id='A08')
    insert(app, 'official', category='competition', contest_id='A08')
    contexts = {c['notice_id']: c for c in repo.candidates(now=NOW)}
    def save(context, rank, date):
        claim = repo.claim(context, now=NOW)
        group = live_group(context['notice_id'], rank=rank, deadline=date)
        group['nodes'][0]['source_origin'] = 'contest_official' if rank == 20 else 'campus_official'
        group['data_source'] = 'live_regex' if rank == 10 else 'live_llm'
        assert repo.finish(claim, [group], now=NOW)
    save(contexts['campus'], 30, '2026-12-15T23:00:00+08:00')
    save(contexts['official'], 20, '2026-12-21T23:00:00+08:00')
    assert repo.snapshot()['nodes'][0]['priority_rank'] == 30
    with app.state.session_factory.begin() as db:
        row = db.get(DecisionRow, ('campus', 'v1'))
        row.decision = row.decision | {'version': 2}
    save(repo.candidates(now=NOW)[0], 10, '2026-12-20T23:00:00+08:00')
    (node,) = repo.snapshot()['nodes']
    assert (node['source_notice_id'], node['priority_rank'], node['end_at']) == (
        'official', 20, '2026-12-21T23:00:00+08:00')


def test_current_source_can_replace_another_notice_whose_decision_was_withdrawn(app):
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    from campus_backend.schedule.repository import ScheduleRepository
    repo = ScheduleRepository(app.state.session_factory)
    insert(app, 'obsolete', category='competition', contest_id='A08')
    first = repo.claim(repo.candidates(now=NOW)[0], now=NOW)
    assert repo.finish(first, [live_group('obsolete', rank=30)], now=NOW)
    with app.state.session_factory.begin() as db:
        decision = db.get(DecisionRow, ('obsolete', 'v1'))
        decision.decision = decision.decision | {'admission': 'excluded', 'category': None, 'version': 2}
    insert(app, 'active', category='competition', contest_id='A08')
    second = repo.claim(repo.candidates(now=NOW)[0], now=NOW)
    assert repo.finish(second, [live_group('active', rank=20)], now=NOW)
    assert repo.snapshot()['nodes'][0]['source_notice_id'] == 'active'


def test_preexisting_shadowed_signature_is_requeued_only_if_its_slot_needs_proof(app):
    from campus_backend.collection.persistence.models import Job
    from campus_backend.notice_decisions.persistence.models import DecisionRow
    from campus_backend.schedule.repository import ScheduleRepository
    repo = ScheduleRepository(app.state.session_factory)
    for key, rank in [('winner', 30), ('archived', 20), ('unrelated', 20)]:
        insert(app, key, category='competition', contest_id='A08')
        context = repo.candidates(now=NOW)[0]
        claim = repo.claim(context, now=NOW)
        assert repo.finish(claim, [live_group(key, rank=rank, stage_type='final' if key == 'unrelated' else 'registration')], now=NOW)
    with app.state.session_factory.begin() as db:
        for key in ('archived', 'unrelated'):
            old = db.get(Job, f'schedule:{key}:v1')
            old.payload = {k: v for k, v in old.payload.items() if k != 'verified_groups'}
        row = db.get(DecisionRow, ('winner', 'v1'))
        row.decision = row.decision | {'version': 2}
    claim = repo.claim(repo.candidates(now=NOW)[0], now=NOW)
    assert repo.finish(claim, [live_group('winner', rank=10)], now=NOW)
    assert [ctx['notice_id'] for ctx in repo.candidates(now=NOW)] == ['archived']
