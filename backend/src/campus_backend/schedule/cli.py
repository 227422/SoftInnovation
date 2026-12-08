"""Operator-only synchronization command, intended after collector completion."""
import json
from campus_backend.core.db import build_engine, make_session_factory
from .repository import ScheduleRepository
from .sync import sync_schedule


def execute(settings, *, limit=100):
    engine = build_engine(settings.database_url)
    try:
        result = sync_schedule(ScheduleRepository(make_session_factory(engine)), limit=limit)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({'error': 'schedule_sync_failed'}, ensure_ascii=False))
        return 1
    finally:
        engine.dispose()
