import pytest

from campus_backend.auth.persistence.models import User
from campus_backend.follows.persistence.models import NoticeFollow
from campus_backend.follows.persistence.repository import SQLAlchemyFollowStore
from campus_backend.notices.persistence.models import Notice


@pytest.fixture
def follow_store(db):
    db.add(User(id='u', email='u@example.test', password_hash='fixture', created_at=1))
    db.add(Notice(id='n', school_id='csu', source_id='source', source_url='https://example.test',
                  title='通知', first_seen_at=1, last_seen_at=1, latest_version='v1', current_version='v1'))
    db.commit()
    return SQLAlchemyFollowStore(db)


def test_canceling_missing_follow_returns_version_zero_without_creating_a_row(db, follow_store):
    assert follow_store.set('u', 'n', False, 1, 1) is None
    assert follow_store.set('u', 'n', False, 0, 2) == {
        'notice_id': 'n', 'starred': False, 'followed_at': None, 'version': 0,
    }
    assert db.get(NoticeFollow, ('u', 'n')) is None


def test_same_follow_state_keeps_version_and_checks_expected_version_first(db, follow_store):
    first = follow_store.set('u', 'n', True, 0, 2)
    assert first == {'notice_id': 'n', 'starred': True, 'followed_at': '1970-01-01T00:00:02+00:00', 'version': 1}
    assert follow_store.set('u', 'n', True, 0, 3) is None
    assert follow_store.set('u', 'n', True, 1, 4) == first
    assert db.get(NoticeFollow, ('u', 'n')).updated_at == 2

    canceled = follow_store.set('u', 'n', False, 1, 5)
    assert canceled == {**first, 'starred': False, 'version': 2}
    assert follow_store.set('u', 'n', False, 1, 6) is None
    assert follow_store.set('u', 'n', False, 2, 7) == canceled
    assert db.get(NoticeFollow, ('u', 'n')).updated_at == 5

    followed_again = follow_store.set('u', 'n', True, None, 8)
    assert followed_again == {**first, 'version': 3}
    assert follow_store.set('u', 'n', True, None, 9) == followed_again
    assert db.get(NoticeFollow, ('u', 'n')).updated_at == 8
