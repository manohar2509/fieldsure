"""Unique per-work-order outbox sequence (approved CR13)."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("outbox_seq", "outbox", ["work_order_id", "seq"], unique=True)


def downgrade() -> None:
    op.drop_index("outbox_seq", table_name="outbox")
