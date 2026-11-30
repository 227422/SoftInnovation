"""Optional display-only region on the student profile."""
from alembic import op
import sqlalchemy as sa

revision = "0008_profile_region"
down_revision = "0007_questionnaire"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("student_profiles", sa.Column("region_id", sa.String(32), nullable=True))
    op.add_column("student_profiles", sa.Column("region_name", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("student_profiles", "region_name")
    op.drop_column("student_profiles", "region_id")
