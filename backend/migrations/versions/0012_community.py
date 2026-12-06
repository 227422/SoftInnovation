"""Add community content, interaction and moderation storage."""

from alembic import op
import sqlalchemy as sa

revision = '0012_community'
down_revision = '0011_notice_reads'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column(
        'avatar_key', sa.String(9),
        sa.CheckConstraint(
            "avatar_key IN ('campus_01', 'campus_02', 'campus_03', 'campus_04', 'campus_05', 'campus_06', "
            "'campus_07', 'campus_08', 'campus_09', 'campus_10', 'campus_11', 'campus_12')",
            name='ck_user_avatar_key',
        ),
        nullable=True,
    ))
    op.create_table(
        'community_posts',
        sa.Column('sequence', sa.Integer(), primary_key=True),
        sa.Column('post_id', sa.String(36), nullable=False, unique=True),
        sa.Column('author_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('topic_tags', sa.JSON(), nullable=False),
        sa.Column('post_type', sa.String(8)),
        sa.Column('notice_id', sa.String(80), sa.ForeignKey('notices.id')),
        sa.Column('contest_id', sa.String()),
        sa.Column('status', sa.String(8), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.CheckConstraint("status IN ('visible', 'pending', 'removed')", name='ck_community_post_status'),
        sa.CheckConstraint("post_type IN ('help', 'answer')", name='ck_community_post_type'),
        sa.CheckConstraint('version >= 1', name='ck_community_post_version'),
    )
    op.create_index('ix_community_posts_status', 'community_posts', ['status'])
    op.create_index('ix_community_posts_author_status', 'community_posts', ['author_id', 'status'])
    op.create_table(
        'community_comments',
        sa.Column('sequence', sa.Integer(), primary_key=True),
        sa.Column('comment_id', sa.String(36), nullable=False, unique=True),
        sa.Column('post_id', sa.String(36), sa.ForeignKey('community_posts.post_id'), nullable=False),
        sa.Column('author_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.String(8), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('reply_to_comment_id', sa.String(36), sa.ForeignKey('community_comments.comment_id')),
        sa.CheckConstraint("status IN ('visible', 'pending', 'removed')", name='ck_community_comment_status'),
    )
    op.create_index('ix_community_comments_post_status', 'community_comments', ['post_id', 'status'])
    for table in ('community_likes', 'community_bookmarks'):
        op.create_table(
            table,
            sa.Column('post_id', sa.String(36), sa.ForeignKey('community_posts.post_id'), primary_key=True),
            sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        )
    op.create_table(
        'community_user_follows',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('target_user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        sa.CheckConstraint('user_id != target_user_id', name='ck_community_follow_other_user'),
    )
    op.create_index('ix_community_user_follows_target_user_id', 'community_user_follows', ['target_user_id'])
    op.create_table(
        'community_reports',
        sa.Column('report_id', sa.String(36), primary_key=True),
        sa.Column('reporter_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('target_type', sa.String(8), nullable=False),
        sa.Column('target_id', sa.String(36), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(8), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('action', sa.String(8)),
        sa.Column('moderator_id', sa.String()),
        sa.Column('resolution_reason', sa.Text()),
        sa.Column('resolved_at', sa.Float()),
        sa.Column('version', sa.Integer(), nullable=False, server_default=sa.text('1')),
        sa.Column('change_id', sa.String(36)),
        sa.CheckConstraint("target_type IN ('post', 'comment')", name='ck_community_report_target'),
        sa.CheckConstraint("status IN ('open', 'resolved')", name='ck_community_report_status'),
        sa.CheckConstraint("action IN ('remove', 'keep')", name='ck_community_report_action'),
    )
    op.create_index(
        'uq_community_open_report', 'community_reports', ['reporter_id', 'target_type', 'target_id'],
        unique=True, sqlite_where=sa.text("status = 'open'"),
    )
    op.create_table(
        'community_idempotency',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('scope', sa.String(64), primary_key=True),
        sa.Column('key', sa.String(128), primary_key=True),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
    )


def downgrade():
    for table in (
        'community_idempotency', 'community_reports', 'community_user_follows',
        'community_bookmarks', 'community_likes', 'community_comments', 'community_posts',
    ):
        op.drop_table(table)
    op.drop_column('users', 'avatar_key')
