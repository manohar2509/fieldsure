"""Work order dispatch pool, idempotency, and technician-to-manager hierarchy (CR21)."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE work_orders ALTER COLUMN assigned_to DROP NOT NULL")
    op.execute(
        "ALTER TABLE work_orders "
        "ADD COLUMN idempotency_key text, "
        "ADD COLUMN priority text NOT NULL DEFAULT 'normal' "
        "CHECK (priority IN ('low', 'normal', 'high', 'urgent')), "
        "ADD COLUMN notes text, "
        "ADD COLUMN created_by text REFERENCES users(id), "
        "ADD COLUMN created_at timestamptz NOT NULL DEFAULT now()"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_work_orders_idempotency_key "
        "ON work_orders (idempotency_key) WHERE idempotency_key IS NOT NULL"
    )
    op.execute(
        "ALTER TABLE technician_profiles "
        "ADD COLUMN manager_id text REFERENCES users(id)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE technician_profiles DROP COLUMN IF EXISTS manager_id")
    op.execute("DROP INDEX IF EXISTS uq_work_orders_idempotency_key")
    op.execute(
        "ALTER TABLE work_orders "
        "DROP COLUMN IF EXISTS created_at, "
        "DROP COLUMN IF EXISTS created_by, "
        "DROP COLUMN IF EXISTS notes, "
        "DROP COLUMN IF EXISTS priority, "
        "DROP COLUMN IF EXISTS idempotency_key"
    )
    op.execute("ALTER TABLE work_orders ALTER COLUMN assigned_to SET NOT NULL")
