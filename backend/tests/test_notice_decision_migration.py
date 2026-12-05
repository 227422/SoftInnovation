"""Upgrade a populated v0008 file in place with no change to previous rows or jobs."""
import sqlite3

from alembic import command
from alembic.script import ScriptDirectory

from campus_backend.core.config import Settings
from campus_backend.database import migration_config


def test_0009_preserves_published_notices_questionnaires_and_follows(tmp_path):
    path = tmp_path / 'pre-migration.db'
    config = migration_config(Settings(database_url=f'sqlite:///{path}'))
    assert ScriptDirectory.from_config(config).get_revision('0009_notice_decisions').down_revision == '0008_profile_region'
    command.upgrade(config, '0008_profile_region')
    tables = ('users', 'student_questionnaires', 'notice_follows', 'notices', 'notice_versions', 'collector_jobs')

    def snapshot(db):
        return {t: db.execute(f'SELECT * FROM {t} ORDER BY rowid').fetchall() for t in tables}

    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute("INSERT INTO users(id,email,password_hash,created_at) VALUES ('u','u@example.test','fixture',1)")
        db.execute("INSERT INTO student_questionnaires VALUES ('u',1,?,NULL,2)", ('{"q2":["q2_1"]}',))
        db.execute("""INSERT INTO notices(id,school_id,source_id,source_url,title,first_seen_at,last_seen_at,
                       latest_version,current_version,fetch_status) VALUES
                       ('n','csu','source','https://example.test','已发布',1,1,'v1','v1','full')""")
        db.execute("""INSERT INTO notice_versions VALUES ('n','v1','{}','{}','{}',1,1)""")
        db.execute("INSERT INTO notice_follows VALUES ('u','n',1,3,1,1)")
        db.execute("""INSERT INTO collector_jobs(id,kind,source_id,payload,state,due_at,attempts,updated_at)
                      VALUES ('document:n:v1','document','source','{}','done',1,1,1)""")
        before = snapshot(db)
    command.upgrade(config, '0009_notice_decisions')
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT version_num FROM alembic_version').fetchone() == ('0009_notice_decisions',)
        assert snapshot(db) == before
        for table in ('notice_decisions', 'contest_policies', 'notice_decision_changes'):
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone() == (0,)
