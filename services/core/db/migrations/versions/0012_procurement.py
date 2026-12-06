"""Procurement lines: fulfilment state, lead time and cost (CR37)."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE reservation_lines "
        "ADD COLUMN fulfilment text, ADD COLUMN eta_days_min integer, "
        "ADD COLUMN eta_days_max integer, ADD COLUMN purchase_cost_paise bigint, "
        "ADD COLUMN received_at timestamptz, ADD COLUMN received_by text, "
        "ADD COLUMN received_via text, "
        "ADD CONSTRAINT reservation_lines_fulfilment_chk CHECK "
        "(fulfilment IS NULL OR fulfilment IN ('requested','ordered','received')), "
        "ADD CONSTRAINT reservation_lines_received_via_chk CHECK "
        "(received_via IS NULL OR received_via IN ('erp','ops')), "
        "ADD CONSTRAINT reservation_lines_eta_chk CHECK "
        "(eta_days_min IS NULL OR (eta_days_min >= 0 AND eta_days_max >= eta_days_min)), "
        "ADD CONSTRAINT reservation_lines_cost_chk CHECK "
        "(purchase_cost_paise IS NULL OR purchase_cost_paise >= 0)"
    )
    op.execute(
        "ALTER TABLE parts "
        "ADD COLUMN lead_time_days_min integer, ADD COLUMN lead_time_days_max integer, "
        "ADD COLUMN purchase_cost_paise bigint, "
        "ADD CONSTRAINT parts_lead_time_chk CHECK "
        "(lead_time_days_min IS NULL OR (lead_time_days_min >= 0 "
        "AND lead_time_days_max >= lead_time_days_min)), "
        "ADD CONSTRAINT parts_purchase_cost_chk CHECK "
        "(purchase_cost_paise IS NULL OR purchase_cost_paise >= 0)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE parts DROP CONSTRAINT IF EXISTS parts_purchase_cost_chk, "
        "DROP CONSTRAINT IF EXISTS parts_lead_time_chk, DROP COLUMN IF EXISTS purchase_cost_paise, "
        "DROP COLUMN IF EXISTS lead_time_days_max, DROP COLUMN IF EXISTS lead_time_days_min"
    )
    op.execute(
        "ALTER TABLE reservation_lines DROP CONSTRAINT IF EXISTS reservation_lines_cost_chk, "
        "DROP CONSTRAINT IF EXISTS reservation_lines_eta_chk, "
        "DROP CONSTRAINT IF EXISTS reservation_lines_received_via_chk, "
        "DROP CONSTRAINT IF EXISTS reservation_lines_fulfilment_chk, "
        "DROP COLUMN IF EXISTS received_via, DROP COLUMN IF EXISTS received_by, "
        "DROP COLUMN IF EXISTS received_at, DROP COLUMN IF EXISTS purchase_cost_paise, "
        "DROP COLUMN IF EXISTS eta_days_max, DROP COLUMN IF EXISTS eta_days_min, "
        "DROP COLUMN IF EXISTS fulfilment"
    )
