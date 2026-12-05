"""Store per-account notice read state independently of content versions."""
from alembic import op
import sqlalchemy as sa

revision = '0011_notice_reads'
down_revision = '0010_user_nickname'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'notice_reads',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('notice_id', sa.String(80), sa.ForeignKey('notices.id'), primary_key=True),
        sa.Column('read', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('updated_at', sa.Float(), nullable=False),
    )


def downgrade():
    op.drop_table('notice_reads')
