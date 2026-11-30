"""Per-account questionnaire answers with a version guard."""
from alembic import op
import sqlalchemy as sa

revision = "0007_questionnaire"
down_revision = "0006_notice_follows"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_questionnaires",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("questionnaire_version", sa.Integer(), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("signature", sa.String(120), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_questionnaire_version"),
    )
    op.create_table(
        "questionnaire_idempotency",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("questionnaire_idempotency")
    op.drop_table("student_questionnaires")
