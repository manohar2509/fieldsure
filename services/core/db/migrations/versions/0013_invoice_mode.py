"""Invoice mode, GST fields on the client and the invoice state row (CR41)."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE clients ADD COLUMN gstin text, ADD COLUMN place_of_supply text, "
        "ADD CONSTRAINT clients_gstin_chk CHECK (gstin IS NULL OR "
        "gstin ~ '^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$')"
    )
    op.execute(
        """
        CREATE TABLE invoices (
          work_order_id text PRIMARY KEY REFERENCES work_orders(id),
          operation_id text NOT NULL,
          mode text NOT NULL CHECK (mode IN ('auto','finance_review')),
          state text NOT NULL CHECK (state IN
            ('draft_pending_review','invoiced','paid','overdue')),
          subtotal_paise bigint NOT NULL CHECK (subtotal_paise >= 0),
          tax_rate_bp integer NOT NULL CHECK (tax_rate_bp >= 0),
          tax_paise bigint NOT NULL CHECK (tax_paise >= 0),
          total_paise bigint NOT NULL CHECK (total_paise = subtotal_paise + tax_paise),
          gstin text,
          place_of_supply text,
          erp_doctype text NOT NULL,
          erp_name text NOT NULL,
          reviewed_by text,
          reviewed_at timestamptz,
          erp_checked_at timestamptz,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS invoices")
    op.execute(
        "ALTER TABLE clients DROP CONSTRAINT IF EXISTS clients_gstin_chk, "
        "DROP COLUMN IF EXISTS place_of_supply, DROP COLUMN IF EXISTS gstin"
    )
