"""Live sessions and fences, confirmation binding, parts per asset, multi-part aliases.

Owner approved change requests 1 and 2 on 3 Dec 2026 (docs/change-requests.md). The frozen
schema.sql stays as the v1 baseline; this revision only adds to it.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Live sessions: one active session per user, epoch per user, turn generation per session.
    op.execute("""
        CREATE TABLE live_sessions (
          id text PRIMARY KEY,
          user_id text NOT NULL REFERENCES users(id),
          epoch integer NOT NULL CHECK (epoch > 0),
          turn integer NOT NULL DEFAULT 0 CHECK (turn >= 0),
          started_at timestamptz NOT NULL DEFAULT now(),
          closed_at timestamptz,
          UNIQUE (user_id, epoch)
        )
    """)
    op.execute("CREATE UNIQUE INDEX live_sessions_one_active ON live_sessions (user_id)"
               " WHERE closed_at IS NULL")

    # Confirmation windows are bound to actor, session, epoch, turn and a unique nonce.
    op.execute("""
        ALTER TABLE confirmations
          ADD COLUMN actor_id text REFERENCES users(id),
          ADD COLUMN session_id text REFERENCES live_sessions(id),
          ADD COLUMN session_epoch integer,
          ADD COLUMN turn integer,
          ADD COLUMN nonce text UNIQUE
    """)
    # Spec section 6: one non-closed window per draft.
    op.execute("CREATE UNIQUE INDEX confirmations_one_open ON confirmations (draft_id)"
               " WHERE NOT closed AND accepted_at IS NULL")

    # 2. Parts fitted to each asset, and one alias that can name several parts.
    op.execute("""
        CREATE TABLE equipment_parts (
          serial_no text NOT NULL REFERENCES equipment(serial_no),
          part_id text NOT NULL REFERENCES parts(id),
          PRIMARY KEY (serial_no, part_id)
        )
    """)
    op.execute("ALTER TABLE part_aliases DROP CONSTRAINT part_aliases_pkey")
    op.execute("ALTER TABLE part_aliases ADD PRIMARY KEY (alias, part_id)")


def downgrade() -> None:
    # Fails if one alias already names several parts. Remove those rows first.
    op.execute("ALTER TABLE part_aliases DROP CONSTRAINT part_aliases_pkey")
    op.execute("ALTER TABLE part_aliases ADD PRIMARY KEY (alias)")
    op.execute("DROP TABLE equipment_parts")
    op.execute("DROP INDEX confirmations_one_open")
    op.execute("""
        ALTER TABLE confirmations
          DROP COLUMN nonce, DROP COLUMN turn, DROP COLUMN session_epoch,
          DROP COLUMN session_id, DROP COLUMN actor_id
    """)
    op.execute("DROP TABLE live_sessions")
