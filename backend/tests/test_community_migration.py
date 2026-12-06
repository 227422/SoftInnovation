"""Round-trip the community schema with foreign keys enabled on existing accounts."""

import sqlite3

import pytest
from alembic import command
from sqlalchemy import inspect

from campus_backend.community.persistence.models import CommunityReport
from campus_backend.core.config import Settings
from campus_backend.core.db import build_engine
from campus_backend.database import migration_config


COMMUNITY_TABLES = {
    'community_posts', 'community_comments', 'community_likes', 'community_bookmarks',
    'community_user_follows', 'community_reports', 'community_idempotency',
}


def _tables(db):
    return {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _snapshot(db, tables):
    return {name: db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() for name in tables}


def test_community_round_trip_preserves_prior_tables_and_user_references(tmp_path):
    path = tmp_path / 'community.db'
    settings = Settings(database_url=f'sqlite:///{path}')
    config = migration_config(settings)
    command.upgrade(config, '0011_notice_reads')
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute("""INSERT INTO users(id,email,password_hash,created_at,nickname) VALUES
                      ('u','fixture@example.test','fixture',1,'校园同学'),
                      ('v','other@example.test','fixture',1,NULL)""")
        db.execute("""INSERT INTO auth_sessions(id,user_id,token_digest,csrf_token,created_at,expires_at)
                      VALUES ('s','u','fixture-digest','fixture-csrf',1,10)""")
        db.execute("""INSERT INTO notices(id,school_id,source_id,source_url,title,first_seen_at,last_seen_at,
                      latest_version,current_version,fetch_status) VALUES
                      ('n','csu','source','https://example.test','已发布',1,1,'v1','v1','full')""")
        db.execute("INSERT INTO notice_reads(user_id,notice_id,read,updated_at) VALUES ('u','n',1,2)")
        tables = _tables(db) - {'alembic_version'}
        before = _snapshot(db, tables)

    engine = build_engine(settings.database_url)
    try:
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.upgrade(config, '0012_community')
            report_columns = {
                column['name']: (column['type'].compile(dialect=engine.dialect), column['nullable'], column['default'])
                for column in inspect(connection).get_columns('community_reports')
            }
            assert report_columns['version'] == ('INTEGER', False, '1')
            assert report_columns['change_id'] == ('VARCHAR(36)', True, None)
            assert report_columns == {
                column.name: (column.type.compile(dialect=engine.dialect), column.nullable,
                              str(column.server_default.arg) if column.server_default is not None else None)
                for column in CommunityReport.__table__.columns
            }
        with sqlite3.connect(path) as db:
            db.execute('PRAGMA foreign_keys=ON')
            assert _tables(db) == tables | COMMUNITY_TABLES | {'alembic_version'}
            assert _snapshot(db, tables - {'users'}) == {
                name: rows for name, rows in before.items() if name != 'users'
            }
            assert db.execute('SELECT id,email,password_hash,created_at,nickname FROM users').fetchall() == before['users']
            assert db.execute('SELECT avatar_key FROM users').fetchall() == [(None,), (None,)]
            db.execute("UPDATE users SET avatar_key='campus_12' WHERE id='u'")
            for invalid in ('external-avatar', 'campus_01\x00suffix'):
                with pytest.raises(sqlite3.IntegrityError):
                    db.execute("UPDATE users SET avatar_key=? WHERE id='u'", (invalid,))
            db.execute("""INSERT INTO community_posts
                          (post_id,author_id,body,topic_tags,notice_id,status,created_at,version)
                          VALUES ('p','u','校园话题','["competition"]','n','visible',3,1)""")
            db.execute("""INSERT INTO community_comments
                          (comment_id,post_id,author_id,body,status,created_at,reply_to_comment_id)
                          VALUES ('c','p','u','评论','visible',4,NULL), ('r','p','u','回复','visible',5,'c')""")
            db.execute("INSERT INTO community_likes(post_id,user_id) VALUES ('p','u')")
            db.execute("INSERT INTO community_bookmarks(post_id,user_id) VALUES ('p','u')")
            db.execute("INSERT INTO community_user_follows(user_id,target_user_id) VALUES ('v','u')")
            db.execute("""INSERT INTO community_reports
                          (report_id,reporter_id,target_type,target_id,reason,status,created_at)
                          VALUES ('r','u','comment','c','审核文字','open',6)""")
            assert db.execute('SELECT version,change_id FROM community_reports').fetchall() == [(1, None)]
            db.execute("""INSERT INTO community_idempotency(user_id,scope,key,request_hash,result)
                          VALUES ('u','posts','request-1','fixture-hash','{"post_id":"p"}')""")
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.downgrade(config, '0011_notice_reads')
        with sqlite3.connect(path) as db:
            assert _tables(db) == tables | {'alembic_version'}
            assert _snapshot(db, tables) == before
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        engine.dispose()
