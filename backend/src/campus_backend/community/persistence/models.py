"""Soft-deletable community content, interaction relationships and replay records."""

from sqlalchemy import JSON, CheckConstraint, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from campus_backend.core.db import Base


class CommunityPost(Base):
    __tablename__ = 'community_posts'
    __table_args__ = (
        CheckConstraint("status IN ('visible', 'pending', 'removed')", name='ck_community_post_status'),
        CheckConstraint("post_type IN ('help', 'answer')", name='ck_community_post_type'),
        CheckConstraint('version >= 1', name='ck_community_post_version'),
        Index('ix_community_posts_status', 'status'),
        Index('ix_community_posts_author_status', 'author_id', 'status'),
    )

    # INTEGER PRIMARY KEY aliases SQLite's rowid so snapshots survive VACUUM.
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[str] = mapped_column(String(36), unique=True)
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'))
    body: Mapped[str] = mapped_column(Text)
    topic_tags: Mapped[list[str]] = mapped_column(JSON)
    post_type: Mapped[str | None] = mapped_column(String(8))
    notice_id: Mapped[str | None] = mapped_column(String(80), ForeignKey('notices.id'))
    contest_id: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[float] = mapped_column(Float)
    version: Mapped[int] = mapped_column(Integer)


class CommunityComment(Base):
    __tablename__ = 'community_comments'
    __table_args__ = (
        CheckConstraint("status IN ('visible', 'pending', 'removed')", name='ck_community_comment_status'),
        Index('ix_community_comments_post_status', 'post_id', 'status'),
    )

    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(36), unique=True)
    post_id: Mapped[str] = mapped_column(String(36), ForeignKey('community_posts.post_id'))
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[float] = mapped_column(Float)
    reply_to_comment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey('community_comments.comment_id')
    )


class CommunityLike(Base):
    __tablename__ = 'community_likes'

    post_id: Mapped[str] = mapped_column(String(36), ForeignKey('community_posts.post_id'), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'), primary_key=True)


class CommunityBookmark(Base):
    __tablename__ = 'community_bookmarks'

    post_id: Mapped[str] = mapped_column(String(36), ForeignKey('community_posts.post_id'), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'), primary_key=True)


class CommunityUserFollow(Base):
    __tablename__ = 'community_user_follows'
    __table_args__ = (CheckConstraint('user_id != target_user_id', name='ck_community_follow_other_user'),)

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'), primary_key=True)
    target_user_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'), primary_key=True, index=True)


class CommunityReport(Base):
    __tablename__ = 'community_reports'
    __table_args__ = (
        CheckConstraint("target_type IN ('post', 'comment')", name='ck_community_report_target'),
        CheckConstraint("status IN ('open', 'resolved')", name='ck_community_report_status'),
        CheckConstraint("action IN ('remove', 'keep')", name='ck_community_report_action'),
        Index(
            'uq_community_open_report', 'reporter_id', 'target_type', 'target_id',
            unique=True, sqlite_where=text("status = 'open'"),
        ),
    )

    report_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reporter_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'))
    target_type: Mapped[str] = mapped_column(String(8))
    target_id: Mapped[str] = mapped_column(String(36))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[float] = mapped_column(Float)
    action: Mapped[str | None] = mapped_column(String(8))
    moderator_id: Mapped[str | None] = mapped_column(String)
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[float | None] = mapped_column(Float)
    version: Mapped[int] = mapped_column(Integer, server_default=text('1'))
    change_id: Mapped[str | None] = mapped_column(String(36))


class CommunityIdempotency(Base):
    __tablename__ = 'community_idempotency'

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey('users.id'), primary_key=True)
    scope: Mapped[str] = mapped_column(String(64), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
