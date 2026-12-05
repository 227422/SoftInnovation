from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import event, func, select

from campus_backend.auth.persistence.models import User
from campus_backend.notices.persistence.models import Notice, NoticeRead
from campus_backend.notices.persistence.read_repository import SQLAlchemyReadStore


@pytest.fixture
def read_records(db):
    db.add_all([
        User(id='u1', email='u1@example.test', password_hash='fixture', created_at=1),
        User(id='u2', email='u2@example.test', password_hash='fixture', created_at=1),
        Notice(id='n1', school_id='csu', source_id='source', source_url='https://example.test/1',
               title='第一条通知', first_seen_at=1, last_seen_at=1, latest_version='v1', current_version='v1'),
        Notice(id='n2', school_id='csu', source_id='source', source_url='https://example.test/2',
               title='第二条通知', first_seen_at=1, last_seen_at=1, latest_version='v1', current_version='v1'),
    ])
    db.commit()


def test_read_state_is_scoped_to_account_and_notice_across_content_changes(db, read_records):
    store = SQLAlchemyReadStore(db)
    assert store.states('u1', []) == {}
    assert store.states('u1', ['n1', 'n2', 'n1']) == {'n1': False, 'n2': False}
    with store.transaction() as writer:
        assert writer is store
        assert writer.set('u1', 'n1', True, 2) == {'notice_id': 'n1', 'read': True}

    notice = db.get(Notice, 'n1')
    notice.current_version = notice.latest_version = 'v2'
    db.commit()

    assert store.states('u1', ['n1', 'n2']) == {'n1': True, 'n2': False}
    assert store.states('u2', ['n1', 'n2']) == {'n1': False, 'n2': False}


def test_same_read_state_preserves_time_and_missing_unread_creates_no_row(db, read_records):
    store = SQLAlchemyReadStore(db)

    def set_state(read, now):
        with store.transaction():
            return store.set('u1', 'n1', read, now)

    assert set_state(False, 2) == {'notice_id': 'n1', 'read': False}
    assert db.get(NoticeRead, ('u1', 'n1')) is None
    assert set_state(True, 3) == set_state(True, 4) == {'notice_id': 'n1', 'read': True}
    assert db.get(NoticeRead, ('u1', 'n1')).updated_at == 3
    assert set_state(False, 5) == set_state(False, 6) == {'notice_id': 'n1', 'read': False}
    row = db.get(NoticeRead, ('u1', 'n1'))
    assert row.read is False and row.updated_at == 5
    assert db.scalar(select(func.count()).select_from(NoticeRead)) == 1


def test_read_write_rolls_back_with_its_caller_transaction(db, read_records):
    store = SQLAlchemyReadStore(db)
    with pytest.raises(RuntimeError, match='abort request'):
        with store.transaction() as writer:
            writer.set('u1', 'n1', True, 2)
            assert writer.states('u1', ['n1']) == {'n1': True}
            raise RuntimeError('abort request')

    assert store.states('u1', ['n1']) == {'n1': False}
    assert db.get(NoticeRead, ('u1', 'n1')) is None


def test_concurrent_first_reads_both_succeed_with_one_row(app, db, read_records):
    gate = Barrier(2)

    def align_writes(conn, cursor, statement, parameters, context, executemany):
        if statement == 'BEGIN IMMEDIATE':
            gate.wait(timeout=5)

    def mark_read(now):
        with app.state.session_factory() as session:
            store = SQLAlchemyReadStore(session)
            with store.transaction() as writer:
                return writer.set('u1', 'n1', True, now)

    event.listen(app.state.engine, 'before_cursor_execute', align_writes)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(mark_read, 2)
            second = pool.submit(mark_read, 3)
            assert first.result(timeout=10) == second.result(timeout=10) == {'notice_id': 'n1', 'read': True}
    finally:
        event.remove(app.state.engine, 'before_cursor_execute', align_writes)

    assert db.scalar(select(func.count()).select_from(NoticeRead)) == 1
    assert SQLAlchemyReadStore(db).states('u1', ['n1']) == {'n1': True}


def test_opposite_read_state_writes_follow_commit_order(app, db, read_records):
    first_written = Event()
    second_attempted = Event()

    def watch_second_write(conn, cursor, statement, parameters, context, executemany):
        if statement == 'BEGIN IMMEDIATE' and first_written.is_set():
            second_attempted.set()

    def mark_state(read, now):
        with app.state.session_factory() as session:
            store = SQLAlchemyReadStore(session)
            with store.transaction() as writer:
                result = writer.set('u1', 'n1', read, now)
                if read:
                    first_written.set()
                    assert second_attempted.wait(timeout=5)
            return result

    event.listen(app.state.engine, 'before_cursor_execute', watch_second_write)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(mark_state, True, 3)
            assert first_written.wait(timeout=5)
            second = pool.submit(mark_state, False, 2)
            assert first.result(timeout=10) == {'notice_id': 'n1', 'read': True}
            assert second.result(timeout=10) == {'notice_id': 'n1', 'read': False}
    finally:
        event.remove(app.state.engine, 'before_cursor_execute', watch_second_write)

    row = db.get(NoticeRead, ('u1', 'n1'))
    assert row.read is False and row.updated_at == 2
