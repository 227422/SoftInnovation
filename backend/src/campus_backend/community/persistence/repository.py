"""Community queries and mutations with plain records at the adapter boundary."""

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from campus_backend.auth.persistence.models import User
from campus_backend.core.persistence import storage_errors, write_transaction
from campus_backend.profile.persistence.models import StudentProfile
from campus_backend.profile.persistence.repository import SQLAlchemyProfileStore
from campus_backend.profile.ports import ProfileRecord
from campus_backend.questionnaire.persistence.models import StudentQuestionnaire

from .models import (
    CommunityBookmark,
    CommunityComment,
    CommunityIdempotency,
    CommunityLike,
    CommunityPost,
    CommunityReport,
    CommunityUserFollow,
)


def _count(model, *conditions):
    return select(func.count()).select_from(model).where(*conditions).scalar_subquery()


def _post_query(viewer_id: str):
    # Each count uses the interaction or comment index within the same SQL read.
    like_post = CommunityLike.post_id == CommunityPost.post_id
    bookmark_post = CommunityBookmark.post_id == CommunityPost.post_id
    return select(
        *CommunityPost.__table__.c,
        select(CommunityLike.post_id).where(like_post, CommunityLike.user_id == viewer_id).exists().label('liked'),
        _count(CommunityLike, like_post).label('like_count'),
        select(CommunityBookmark.post_id).where(
            bookmark_post, CommunityBookmark.user_id == viewer_id
        ).exists().label('bookmarked'),
        _count(CommunityBookmark, bookmark_post).label('bookmark_count'),
        _count(
            CommunityComment, CommunityComment.post_id == CommunityPost.post_id,
            CommunityComment.status == 'visible',
        ).label('comment_count'),
    )


class SQLAlchemyCommunityStore:
    def __init__(self, db: Session):
        self.db = db

    @contextmanager
    def transaction(self) -> Iterator['SQLAlchemyCommunityStore']:
        with write_transaction(self.db):
            yield self

    @contextmanager
    def read_transaction(self) -> Iterator['SQLAlchemyCommunityStore']:
        with storage_errors():
            connection = self.db.connection()
            # A Session can already be active after auth without SQLite starting a transaction.
            if connection.connection.driver_connection.in_transaction:
                yield self
                return
            try:
                connection.exec_driver_sql('BEGIN')
                yield self
            finally:
                self.db.rollback()

    def _one(self, query) -> dict | None:
        with storage_errors():
            self.db.flush()
            row = self.db.execute(query).mappings().one_or_none()
            return dict(row) if row is not None else None

    def _all(self, query) -> list[dict]:
        with storage_errors():
            self.db.flush()
            return [dict(row) for row in self.db.execute(query).mappings()]

    def get_user(self, user_id: str) -> dict | None:
        return self._one(select(
            User.id.label('author_id'), User.nickname, User.avatar_key,
            StudentProfile.grade, StudentProfile.college_id, StudentProfile.education_stage, StudentProfile.region_name,
            StudentQuestionnaire.signature,
        ).select_from(User).outerjoin(
            StudentProfile, StudentProfile.user_id == User.id,
        ).outerjoin(
            StudentQuestionnaire, StudentQuestionnaire.user_id == User.id,
        ).where(User.id == user_id))

    def get_profile(self, user_id: str) -> ProfileRecord | None:
        with storage_errors():
            self.db.flush()
            return SQLAlchemyProfileStore(self.db).get_profile(user_id)

    def update_public_profile(self, user_id: str, changes: dict) -> None:
        values = {field: changes[field] for field in ('nickname', 'avatar_key') if field in changes}
        if values:
            self.db.execute(update(User).where(User.id == user_id).values(**values))

    def user_counts(self, user_id: str) -> dict:
        row = self._one(select(
            _count(CommunityPost, CommunityPost.author_id == user_id,
                   CommunityPost.status == 'visible').label('post_count'),
            _count(CommunityUserFollow, CommunityUserFollow.target_user_id == user_id).label('follower_count'),
            _count(CommunityUserFollow, CommunityUserFollow.user_id == user_id).label('following_count'),
        ))
        assert row is not None
        return row

    def get_post(self, post_id: str, viewer_id: str) -> dict | None:
        return self._one(_post_query(viewer_id).where(CommunityPost.post_id == post_id))

    def list_posts(self, viewer_id: str) -> list[dict]:
        return self._all(_post_query(viewer_id).where(CommunityPost.status == 'visible'))

    def add_post(self, values: dict) -> None:
        self.db.execute(insert(CommunityPost).values(**values))

    def update_post(self, post_id: str, changes: dict, expected_version: int) -> bool:
        changed = self.db.execute(update(CommunityPost).where(
            CommunityPost.post_id == post_id, CommunityPost.version == expected_version,
        ).values(**changes, version=CommunityPost.version + 1))
        return changed.rowcount == 1

    def set_post_status(self, post_id: str, status: str) -> None:
        self.db.execute(update(CommunityPost).where(
            CommunityPost.post_id == post_id, CommunityPost.status != status,
        ).values(status=status, version=CommunityPost.version + 1))

    def get_comment(self, comment_id: str) -> dict | None:
        return self._one(select(CommunityComment.__table__).where(CommunityComment.comment_id == comment_id))

    def list_comments(self, post_id: str) -> list[dict]:
        return self._all(select(CommunityComment.__table__).where(
            CommunityComment.post_id == post_id, CommunityComment.status == 'visible',
        ))

    def add_comment(self, values: dict) -> None:
        self.db.execute(insert(CommunityComment).values(**values))

    def set_comment_status(self, comment_id: str, status: str) -> None:
        self.db.execute(update(CommunityComment).where(
            CommunityComment.comment_id == comment_id,
        ).values(status=status))

    def _set_relation(self, model, keys: dict, enabled: bool) -> None:
        if enabled:
            self.db.execute(sqlite_insert(model).values(**keys).on_conflict_do_nothing())
        else:
            self.db.execute(delete(model).filter_by(**keys))

    def set_like(self, user_id: str, post_id: str, liked: bool) -> None:
        self._set_relation(CommunityLike, {'user_id': user_id, 'post_id': post_id}, liked)

    def set_bookmark(self, user_id: str, post_id: str, bookmarked: bool) -> None:
        self._set_relation(CommunityBookmark, {'user_id': user_id, 'post_id': post_id}, bookmarked)

    def following_ids(self, user_id: str) -> set[str]:
        with storage_errors():
            self.db.flush()
            return set(self.db.scalars(select(CommunityUserFollow.target_user_id).where(
                CommunityUserFollow.user_id == user_id,
            )))

    def set_follow(self, user_id: str, target_user_id: str, following: bool) -> None:
        self._set_relation(CommunityUserFollow, {'user_id': user_id, 'target_user_id': target_user_id}, following)

    def get_replay(self, user_id: str, scope: str, key: str) -> dict | None:
        return self._one(select(CommunityIdempotency.request_hash, CommunityIdempotency.result).where(
            CommunityIdempotency.user_id == user_id, CommunityIdempotency.scope == scope,
            CommunityIdempotency.key == key,
        ))

    def put_replay(self, user_id: str, scope: str, key: str, request_hash: str, result: dict) -> None:
        self.db.execute(insert(CommunityIdempotency).values(
            user_id=user_id, scope=scope, key=key, request_hash=request_hash, result=result,
        ))

    def find_open_report(self, user_id: str, target_type: str, target_id: str) -> dict | None:
        return self._one(select(CommunityReport.__table__).where(
            CommunityReport.reporter_id == user_id, CommunityReport.target_type == target_type,
            CommunityReport.target_id == target_id, CommunityReport.status == 'open',
        ))

    def get_report(self, report_id: str) -> dict | None:
        return self._one(select(CommunityReport.__table__).where(CommunityReport.report_id == report_id))

    def add_report(self, values: dict) -> None:
        self.db.execute(insert(CommunityReport).values(**values))

    def resolve_report(
        self, report_id: str, action: str, moderator_id: str, reason: str, now: float,
        *, expected_version: int, change_id: str,
    ) -> bool:
        changed = self.db.execute(update(CommunityReport).where(
            CommunityReport.report_id == report_id, CommunityReport.status == 'open',
            CommunityReport.version == expected_version,
        ).values(
            status='resolved', action=action, moderator_id=moderator_id, resolution_reason=reason, resolved_at=now,
            version=CommunityReport.version + 1, change_id=change_id,
        ))
        return changed.rowcount == 1
