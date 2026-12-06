"""Exercise the community storage contract with real SQLite transactions."""

import pytest

from campus_backend.auth.persistence.models import User
from campus_backend.core.db import Base, build_engine, make_session_factory
from campus_backend.core.storage import StorageConflict
from campus_backend.profile.persistence.models import StudentProfile
from campus_backend.questionnaire.persistence.models import StudentQuestionnaire


@pytest.fixture
def store_factory(tmp_path):
    from campus_backend.community.persistence.repository import SQLAlchemyCommunityStore

    engine = build_engine(f'sqlite:///{tmp_path / "community.db"}')
    Base.metadata.create_all(engine)
    sessions = make_session_factory(engine)
    with sessions.begin() as db:
        db.add_all([
            User(id='owner', email='owner@example.test', password_hash='fixture', created_at=1),
            User(id='viewer', email='viewer@example.test', password_hash='fixture', created_at=1),
        ])
    yield sessions, SQLAlchemyCommunityStore
    engine.dispose()


def _post(post_id='post', **changes):
    return {
        'post_id': post_id, 'author_id': 'owner', 'body': '原帖', 'topic_tags': ['competition'],
        'post_type': 'help', 'notice_id': None, 'contest_id': None, 'status': 'visible',
        'version': 1, 'created_at': 100.25, **changes,
    }


def _comment(comment_id='comment', **changes):
    return {
        'comment_id': comment_id, 'post_id': 'post', 'author_id': 'viewer', 'body': '评论',
        'reply_to_comment_id': None, 'status': 'visible', 'created_at': 100.50, **changes,
    }


def test_public_user_projection_and_partial_update_exclude_private_data(store_factory):
    sessions, make_store = store_factory
    with sessions.begin() as db:
        db.add(StudentProfile(user_id='owner', school_id='s', school_name='学校', college_id='c',
                              college_name='学院', major_id='m', major_name='专业', grade=2, version=1,
                              education_stage='undergraduate', region_name='湖南'))
        db.add(StudentQuestionnaire(user_id='owner', questionnaire_version=2, answers={'q1': []},
                                    signature='校园生活', version=1))
    with sessions() as db:
        store = make_store(db)
        assert store.get_user('missing') is None
        assert store.get_profile('viewer') is None
        assert store.get_profile('owner').major_id == 'm'
        assert store.get_user('owner') == {
            'author_id': 'owner', 'nickname': None, 'avatar_key': None, 'grade': 2, 'college_id': 'c',
            'education_stage': 'undergraduate', 'region_name': '湖南', 'signature': '校园生活',
        }
        with store.transaction():
            store.update_public_profile('owner', {'nickname': '小明', 'avatar_key': 'campus_01'})
            store.update_public_profile('owner', {'avatar_key': None})
            assert store.get_user('owner')['avatar_key'] is None
        assert store.get_user('owner')['nickname'] == '小明'


def test_post_version_and_membership_include_only_visible_posts(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        store = make_store(db)
        with store.transaction() as tx:
            tx.add_post(_post())
            first_sequence = tx.get_post('post', 'viewer')['sequence']
            tx.add_post(_post('second', status='pending'))
            assert tx.get_post('second', 'viewer')['sequence'] > first_sequence > 0
            assert tx.update_post('post', {'body': '编辑', 'topic_tags': ['research']}, 1)
            assert not tx.update_post('post', {'body': '过期编辑'}, 1)
            assert tx.get_post('post', 'viewer') == {
                **_post(body='编辑', topic_tags=['research'], version=2), 'sequence': first_sequence,
                'liked': False, 'like_count': 0, 'bookmarked': False, 'bookmark_count': 0,
                'comment_count': 0,
            }
            assert [post['post_id'] for post in tx.list_posts('viewer')] == ['post']
            tx.set_post_status('post', 'removed')
            tx.set_post_status('post', 'removed')
            assert tx.get_post('post', 'viewer')['version'] == 3
            assert tx.list_posts('viewer') == []
            assert tx.user_counts('owner')['post_count'] == 0
    with sessions() as db:
        assert make_store(db).get_post('post', 'viewer')['sequence'] == first_sequence


def test_post_list_preserves_viewer_interactions_for_visible_rows(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        store = make_store(db)
        with store.transaction() as tx:
            tx.add_post(_post())
            tx.add_post(_post('pending', status='pending'))
            tx.add_post(_post('visible'))
            tx.set_bookmark('viewer', 'visible', True)
            tx.set_post_status('post', 'removed')

            [visible] = tx.list_posts('viewer')
            assert visible['post_id'] == 'visible'
            assert visible['status'] == 'visible'
            assert visible['bookmarked'] is True
            assert visible['bookmark_count'] == 1


def test_read_snapshot_keeps_comment_count_and_rows_consistent_during_commit(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        # Let the other connection commit even while the reader holds its snapshot.
        assert db.connection().exec_driver_sql('PRAGMA journal_mode=WAL').scalar_one() == 'wal'
    with sessions() as read_db, sessions() as write_db:
        reader, writer = make_store(read_db), make_store(write_db)
        with writer.transaction() as tx:
            tx.add_post(_post())

        assert reader.get_user('viewer') is not None
        with reader.read_transaction() as view:
            assert view.get_post('post', 'viewer')['comment_count'] == 0
            with writer.transaction() as tx:
                tx.add_comment(_comment())
            assert view.list_comments('post') == []

        with reader.read_transaction() as view:
            assert view.get_post('post', 'viewer')['comment_count'] == 1
            assert [comment['comment_id'] for comment in view.list_comments('post')] == ['comment']


def test_read_snapshot_inside_write_does_not_rollback_profile_change(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        store = make_store(db)
        with store.transaction() as tx:
            tx.update_public_profile('owner', {'nickname': '小明'})
            with tx.read_transaction() as view:
                assert view.get_user('owner')['nickname'] == '小明'
    with sessions() as db:
        assert make_store(db).get_user('owner')['nickname'] == '小明'


def test_interactions_and_comment_counts_follow_authoritative_rows(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        store = make_store(db)
        with store.transaction() as tx:
            tx.add_post(_post())
            tx.add_comment(_comment())
            tx.add_comment(_comment('reply', reply_to_comment_id='comment'))
            tx.add_comment(_comment('pending', status='pending'))
            tx.set_like('viewer', 'post', True)
            tx.set_like('viewer', 'post', True)
            tx.set_bookmark('viewer', 'post', True)
            tx.set_bookmark('viewer', 'post', True)
            tx.set_follow('viewer', 'owner', True)
            tx.set_follow('viewer', 'owner', True)

            assert tx.get_comment('reply')['reply_to_comment_id'] == 'comment'
            assert tx.get_comment('reply')['sequence'] > tx.get_comment('comment')['sequence'] > 0
            assert {item['comment_id'] for item in tx.list_comments('post')} == {'comment', 'reply'}
            [post] = tx.list_posts('viewer')
            assert (post['liked'], post['like_count'], post['bookmarked'], post['bookmark_count'],
                    post['comment_count']) == (True, 1, True, 1, 2)
            assert tx.get_post('post', 'owner')['liked'] is False
            assert tx.get_post('post', 'owner')['bookmarked'] is False
            assert tx.following_ids('viewer') == {'owner'}
            assert tx.user_counts('owner') == {'post_count': 1, 'follower_count': 1, 'following_count': 0}
            assert tx.user_counts('viewer') == {'post_count': 0, 'follower_count': 0, 'following_count': 1}

            tx.set_like('viewer', 'post', False)
            tx.set_bookmark('viewer', 'post', False)
            tx.set_follow('viewer', 'owner', False)
            tx.set_comment_status('comment', 'removed')
            assert tx.get_comment('comment')['status'] == 'removed'
            assert [item['comment_id'] for item in tx.list_comments('post')] == ['reply']
            post = tx.get_post('post', 'viewer')
            assert (post['like_count'], post['bookmark_count'], post['comment_count']) == (0, 0, 1)
            assert tx.following_ids('viewer') == set()
            assert tx.user_counts('owner')['follower_count'] == 0


def test_creating_content_and_its_replay_roll_back_together(store_factory):
    sessions, make_store = store_factory
    with sessions() as db:
        store = make_store(db)
        with pytest.raises(RuntimeError, match='abort'):
            with store.transaction() as tx:
                tx.add_post(_post())
                tx.put_replay('owner', 'post', 'request-1', 'hash-post', {'post_id': 'post'})
                assert tx.get_replay('owner', 'post', 'request-1') == {
                    'request_hash': 'hash-post', 'result': {'post_id': 'post'},
                }
                raise RuntimeError('abort')

    with sessions() as db:
        store = make_store(db)
        assert store.get_post('post', 'viewer') is None
        assert store.get_replay('owner', 'post', 'request-1') is None
        with store.transaction() as tx:
            tx.put_replay('owner', 'post', 'request-1', 'hash-post', {'post_id': 'post'})
            tx.put_replay('owner', 'report', 'request-1', 'hash-report', {'report_id': 'report'})
        assert store.get_replay('owner', 'report', 'request-1')['request_hash'] == 'hash-report'
        assert store.get_replay('viewer', 'report', 'request-1') is None


def test_report_has_unique_open_record_and_preserves_resolution_history(store_factory):
    sessions, make_store = store_factory
    report = {
        'report_id': 'report', 'reporter_id': 'viewer', 'target_type': 'post', 'target_id': 'post',
        'reason': '举报原因', 'status': 'open', 'created_at': 101.25,
    }
    change_id = '9c68d398-30fe-4619-a4ef-33fd05c0822b'
    other_change_id = 'c8cdf4a2-4111-4781-a4ca-51eff141d304'
    with sessions() as db:
        store = make_store(db)
        with store.transaction() as tx:
            tx.add_post(_post())
            tx.add_report(report)
            opened = tx.find_open_report('viewer', 'post', 'post')
            assert opened == {
                **report, 'version': 1, 'change_id': None, 'action': None, 'moderator_id': None,
                'resolution_reason': None, 'resolved_at': None,
            }

        with pytest.raises(StorageConflict):
            with store.transaction() as tx:
                tx.add_report({**report, 'report_id': 'duplicate'})

        with store.transaction() as tx:
            assert tx.resolve_report(
                'report', 'remove', 'other', '版本冲突', 102.00,
                expected_version=0, change_id=other_change_id,
            ) is False
            assert tx.get_report('report') == opened
            assert tx.resolve_report(
                'report', 'keep', 'maintainer', '处理理由', 102.50,
                expected_version=1, change_id=change_id,
            ) is True
            assert tx.find_open_report('viewer', 'post', 'post') is None
            for expected_version in (1, 2):
                assert tx.resolve_report(
                    'report', 'remove', 'other', '重复处理', 103.00,
                    expected_version=expected_version, change_id=other_change_id,
                ) is False
            tx.add_report({**report, 'report_id': 'next'})
        assert store.get_report('report') == {
            **report, 'status': 'resolved', 'version': 2, 'change_id': change_id,
            'action': 'keep', 'moderator_id': 'maintainer',
            'resolution_reason': '处理理由', 'resolved_at': 102.50,
        }
        assert store.find_open_report('viewer', 'post', 'post')['report_id'] == 'next'
