"""Durable job conversation mapping, separate from safety sessions (approved CR32)."""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE voice_conversations (
          id text PRIMARY KEY,
          namespace text NOT NULL,
          work_order_id text NOT NULL REFERENCES work_orders(id),
          actor_id text NOT NULL REFERENCES users(id),
          owner_session_id text REFERENCES live_sessions(id),
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (namespace, work_order_id, actor_id)
        )
    """)
    op.execute("""
        CREATE TABLE voice_connections (
          session_id text PRIMARY KEY REFERENCES live_sessions(id),
          conversation_id text NOT NULL REFERENCES voice_conversations(id),
          released_at timestamptz
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE voice_connections")
    op.execute("DROP TABLE voice_conversations")
