"""Public nickname upgrades preserve old accounts and existing rows."""
import sqlite3

from alembic import command

from campus_backend.core.config import Settings
from campus_backend.database import migration_config


def test_nullable_nickname_migration_roundtrip_preserves_users(tmp_path):
    path = tmp_path / 'nickname.db'
    config = migration_config(Settings(database_url=f'sqlite:///{path}'))
    command.upgrade(config, '0009_notice_decisions')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES ('u','fixture@example.test','fixture',1)")
        before = db.execute('SELECT id,email,password_hash,created_at FROM users').fetchall()
    command.upgrade(config, 'head')
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT id,email,password_hash,created_at FROM users').fetchall() == before
        assert db.execute('SELECT nickname FROM users').fetchall() == [(None,)]
        db.execute("UPDATE users SET nickname='校园甲'")
    command.downgrade(config, '0009_notice_decisions')
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT id,email,password_hash,created_at FROM users').fetchall() == before
        assert 'nickname' not in [row[1] for row in db.execute('PRAGMA table_info(users)')]
    command.upgrade(config, 'head')
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT nickname FROM users').fetchall() == [(None,)]
