"""Work-order conversation turns for voice continuity (CR22)."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE work_order_turns (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          seq bigint GENERATED ALWAYS AS IDENTITY,
          work_order_id text NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
          actor_id text REFERENCES users(id),
          speaker text NOT NULL CHECK (speaker IN ('user', 'model')),
          text text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute(
        "CREATE INDEX idx_work_order_turns_wo_seq "
        "ON work_order_turns (work_order_id, seq DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS work_order_turns")
