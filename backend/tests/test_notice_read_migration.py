import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from campus_backend.core.config import Settings
from campus_backend.core.db import build_engine
from campus_backend.database import migration_config
from campus_backend.metadata import metadata


def test_notice_reads_roundtrip_preserves_existing_data_and_matches_models(tmp_path):
    path = tmp_path / 'notice-reads.db'
    settings = Settings(database_url=f'sqlite:///{path}')
    config = migration_config(settings)
    command.upgrade(config, '0010_user_nickname')
    tables = ('users', 'notices', 'notice_versions', 'notice_follows')

    def snapshot(db):
        return {table: db.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall() for table in tables}

    def schema_tables(db):
        return set(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())

    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute("""INSERT INTO users(id,email,password_hash,created_at,nickname)
                      VALUES ('u','u@example.test','fixture',1,'校园同学')""")
        db.execute("""INSERT INTO notices(id,school_id,source_id,source_url,title,first_seen_at,last_seen_at,
                      latest_version,current_version,fetch_status) VALUES
                      ('n','csu','source','https://example.test','已发布',1,1,'v1','v1','full')""")
        db.execute("INSERT INTO notice_versions VALUES ('n','v1','{}','{}','{}',1,1)")
        db.execute("INSERT INTO notice_follows VALUES ('u','n',1,3,1,1)")
        before = snapshot(db)
        previous_tables = schema_tables(db)

    command.upgrade(config, '0011_notice_reads')
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        assert snapshot(db) == before
        assert schema_tables(db) == previous_tables | {('notice_reads',)}
        assert db.execute('SELECT * FROM notice_reads').fetchall() == []
        db.execute("INSERT INTO notice_reads(user_id,notice_id,updated_at) VALUES ('u','n',2)")
        assert db.execute('SELECT user_id,notice_id,read,updated_at FROM notice_reads').fetchall() == [('u', 'n', 0, 2)]
        for user, notice in [('missing', 'n'), ('u', 'missing'), ('u', 'n')]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute('INSERT INTO notice_reads(user_id,notice_id,updated_at) VALUES (?,?,3)', (user, notice))

    engine = build_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), metadata) == []
    finally:
        engine.dispose()

    command.downgrade(config, '0010_user_nickname')
    with sqlite3.connect(path) as db:
        assert schema_tables(db) == previous_tables
        assert snapshot(db) == before
