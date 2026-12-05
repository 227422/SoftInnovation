"""Version decisions separately from source documents and reviewed competition policy."""
from alembic import op
import sqlalchemy as sa

revision = '0009_notice_decisions'
down_revision = '0008_profile_region'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('notice_decisions', sa.Column('notice_id', sa.String, primary_key=True),
                    sa.Column('content_version', sa.String, primary_key=True),
                    sa.Column('decision', sa.JSON, nullable=False), sa.Column('corrected', sa.Boolean, nullable=False),
                    sa.Column('topic', sa.JSON, nullable=False), sa.Column('method', sa.String, nullable=False),
                    sa.Column('edition', sa.String, nullable=True),
                    sa.ForeignKeyConstraint(['notice_id','content_version'],
                                            ['notice_versions.notice_id','notice_versions.content_version']))
    op.create_table('contest_policies', sa.Column('contest_id', sa.String, primary_key=True),
                    sa.Column('edition', sa.String, primary_key=True), sa.Column('basis_key', sa.String, primary_key=True),
                    sa.Column('version', sa.Integer, nullable=False), sa.Column('record', sa.JSON, nullable=False))
    op.create_table('notice_decision_changes', sa.Column('id', sa.String, primary_key=True),
                    sa.Column('entry', sa.JSON, nullable=False))


def downgrade():
    op.drop_table('notice_decision_changes')
    op.drop_table('contest_policies')
    op.drop_table('notice_decisions')
