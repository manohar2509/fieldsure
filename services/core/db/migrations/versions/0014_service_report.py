"""Service report: work notes, customer sign-off, photos, customer links (CR40)."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE service_reports ("
        "work_order_id text PRIMARY KEY REFERENCES work_orders(id), "
        "notes text NOT NULL DEFAULT '' CHECK (char_length(notes) <= 2000), "
        "version integer NOT NULL DEFAULT 1 CHECK (version > 0), "
        "updated_by text, updated_at timestamptz NOT NULL DEFAULT now(), "
        "signed_name text, signature_kind text, signature_data text, "
        "signed_at timestamptz, signed_recorded_by text, "
        "CONSTRAINT service_reports_signature_kind_chk CHECK "
        "(signature_kind IS NULL OR signature_kind IN ('drawn','typed')), "
        "CONSTRAINT service_reports_signed_name_chk CHECK "
        "(signed_name IS NULL OR char_length(signed_name) BETWEEN 2 AND 120), "
        "CONSTRAINT service_reports_signature_size_chk CHECK "
        "(signature_data IS NULL OR char_length(signature_data) <= 60000), "
        "CONSTRAINT service_reports_signoff_whole_chk CHECK "
        "((signed_name IS NULL AND signature_kind IS NULL AND signature_data IS NULL "
        "AND signed_at IS NULL AND signed_recorded_by IS NULL) OR "
        "(signed_name IS NOT NULL AND signature_kind IS NOT NULL AND signature_data IS NOT NULL "
        "AND signed_at IS NOT NULL AND signed_recorded_by IS NOT NULL)))"
    )
    op.execute(
        "CREATE TABLE report_photos ("
        "id text PRIMARY KEY, "
        "work_order_id text NOT NULL REFERENCES work_orders(id), "
        "kind text NOT NULL CHECK (kind IN ('before','after')), "
        "content_type text NOT NULL CHECK (content_type IN "
        "('image/jpeg','image/png','image/webp')), "
        "size_bytes integer NOT NULL CHECK (size_bytes > 0), "
        "sha256 text NOT NULL, "
        "storage_key text NOT NULL UNIQUE, "
        "uploaded_by text NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "retain_until timestamptz NOT NULL, "
        "purged_at timestamptz)"
    )
    op.execute("CREATE INDEX report_photos_wo_idx ON report_photos (work_order_id)")
    op.execute(
        "CREATE TABLE report_links ("
        "id text PRIMARY KEY, "
        "work_order_id text NOT NULL REFERENCES work_orders(id), "
        "token_hash text NOT NULL UNIQUE, "
        "created_by text NOT NULL, "
        "created_at timestamptz NOT NULL DEFAULT now(), "
        "expires_at timestamptz NOT NULL, "
        "revoked_at timestamptz, revoked_by text, "
        "CHECK (expires_at > created_at))"
    )
    op.execute("CREATE INDEX report_links_wo_idx ON report_links (work_order_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS report_links")
    op.execute("DROP TABLE IF EXISTS report_photos")
    op.execute("DROP TABLE IF EXISTS service_reports")
