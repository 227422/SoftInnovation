"""Add an optional public nickname without deriving it from account email."""
from alembic import op
import sqlalchemy as sa

revision = '0010_user_nickname'
down_revision = '0009_notice_decisions'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('nickname', sa.String(255), nullable=True))


def downgrade():
    op.drop_column('users', 'nickname')
