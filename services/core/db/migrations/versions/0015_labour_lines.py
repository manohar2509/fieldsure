"""Labour and service lines with editable rate card (CR42, S3)."""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE contracts ADD COLUMN tier text")
    op.execute(
        "CREATE TABLE rate_cards ("
        "id text PRIMARY KEY, "
        "name text NOT NULL, "
        "unit text NOT NULL CHECK (unit IN ('hr','visit')), "
        "service_type text NOT NULL, "
        "default_rate_paise bigint NOT NULL CHECK (default_rate_paise >= 0), "
        "cost_paise bigint NOT NULL DEFAULT 0 CHECK (cost_paise >= 0), "
        "min_qty integer NOT NULL DEFAULT 1 CHECK (min_qty >= 1), "
        "max_qty integer NOT NULL DEFAULT 24 CHECK (max_qty >= min_qty), "
        "active boolean NOT NULL DEFAULT true)"
    )
    op.execute(
        "CREATE TABLE rate_card_rates ("
        "service_id text NOT NULL REFERENCES rate_cards(id), "
        "scope_key text NOT NULL, "
        "tier text, "
        "client_id text REFERENCES clients(id), "
        "rate_paise bigint NOT NULL CHECK (rate_paise >= 0), "
        "PRIMARY KEY (service_id, scope_key), "
        "CHECK (tier IS NOT NULL OR client_id IS NOT NULL))"
    )
    op.execute(
        "ALTER TABLE operation_lines ADD COLUMN line_kind text NOT NULL DEFAULT 'part' "
        "CHECK (line_kind IN ('part','labour'))"
    )
    # Provisional default rate card (owner-editable table; travel time is non-billable for now).
    op.execute(
        "INSERT INTO rate_cards "
        "(id, name, unit, service_type, default_rate_paise, cost_paise, min_qty, max_qty, active) "
        "VALUES "
        "('LAB-DIAGNOSTIC', 'Diagnostic visit', 'visit', 'diagnostic', 80000, 40000, 1, 5, true), "
        "('LAB-REPAIR-HR', 'Technician repair labour', 'hr', 'repair', 60000, 30000, 1, 24, true), "
        "('LAB-PM-VISIT', 'Preventive maintenance visit', 'visit', "
        "'pm_visit', 120000, 60000, 1, 5, true) "
        "ON CONFLICT (id) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE operation_lines DROP COLUMN IF EXISTS line_kind")
    op.execute("DROP TABLE IF EXISTS rate_card_rates")
    op.execute("DROP TABLE IF EXISTS rate_cards")
    op.execute("ALTER TABLE contracts DROP COLUMN IF EXISTS tier")
