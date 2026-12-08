"""Persist verified schedule editions and independently merged time nodes."""
from alembic import op
import sqlalchemy as sa

revision = '0013_schedule_live'
down_revision = '0012_community'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('contest_live_editions',
        sa.Column('contest_id', sa.String(), primary_key=True),
        sa.Column('edition_key', sa.String(), primary_key=True),
        sa.Column('track_key', sa.String(), primary_key=True),
        sa.Column('edition_label', sa.String(), nullable=False),
        sa.Column('data_source', sa.String(), nullable=False),
        sa.Column('updated_at', sa.Float(), nullable=False),
        sa.Column('last_notice_id', sa.String()))
    op.create_table('contest_live_nodes',
        sa.Column('contest_id', sa.String(), primary_key=True),
        sa.Column('edition_key', sa.String(), primary_key=True),
        sa.Column('track_key', sa.String(), primary_key=True),
        sa.Column('stage_type', sa.String(), primary_key=True),
        sa.Column('stage', sa.String(), nullable=False),
        sa.Column('start_at', sa.String()), sa.Column('end_at', sa.String()),
        sa.Column('precision', sa.String(), nullable=False),
        sa.Column('priority_rank', sa.Integer(), nullable=False),
        sa.Column('source_origin', sa.String(), nullable=False),
        sa.Column('source_notice_id', sa.String()), sa.Column('source_url', sa.Text()),
        sa.Column('evidence_quote', sa.Text(), nullable=False),
        sa.Column('published_at', sa.String(), nullable=False),
        sa.Column('extracted_at', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['contest_id','edition_key','track_key'],
            ['contest_live_editions.contest_id','contest_live_editions.edition_key',
             'contest_live_editions.track_key']))
    op.create_index('ix_contest_live_nodes_source_notice_id', 'contest_live_nodes', ['source_notice_id'])


def downgrade():
    op.drop_table('contest_live_nodes')
    op.drop_table('contest_live_editions')
