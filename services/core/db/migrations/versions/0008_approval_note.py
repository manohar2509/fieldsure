"""The manager's decision note on the approval row (CR29)."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE approvals ADD COLUMN IF NOT EXISTS note text")


def downgrade() -> None:
    op.execute("ALTER TABLE approvals DROP COLUMN IF EXISTS note")
