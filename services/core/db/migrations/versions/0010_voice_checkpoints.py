"""Provider checkpoints and safe ADK generations (approved CR32)."""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE voice_conversations
        ADD COLUMN adk_session_id text,
        ADD COLUMN generation integer NOT NULL DEFAULT 1 CHECK (generation > 0),
        ADD COLUMN drained boolean NOT NULL DEFAULT false,
        ADD COLUMN provider_handle text,
        ADD COLUMN handle_sequence integer NOT NULL DEFAULT 0,
        ADD COLUMN config_hash text,
        ADD COLUMN checkpoint_at timestamptz""")
    op.execute("UPDATE voice_conversations SET adk_session_id = id")
    op.execute("ALTER TABLE voice_conversations ALTER COLUMN adk_session_id SET NOT NULL")
    op.execute("""ALTER TABLE voice_connections
        ADD COLUMN adk_session_id text,
        ADD COLUMN generation integer NOT NULL DEFAULT 1 CHECK (generation > 0)""")
    # Before this feature, ADK used the safety session ID, not the job mapping ID.
    op.execute("UPDATE voice_connections SET adk_session_id = session_id")
    op.execute("ALTER TABLE voice_connections ALTER COLUMN adk_session_id SET NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE voice_connections DROP COLUMN generation, DROP COLUMN adk_session_id")
    op.execute("""ALTER TABLE voice_conversations
        DROP COLUMN checkpoint_at, DROP COLUMN config_hash, DROP COLUMN handle_sequence,
        DROP COLUMN provider_handle, DROP COLUMN drained, DROP COLUMN generation,
        DROP COLUMN adk_session_id""")
