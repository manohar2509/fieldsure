"""Job detail fields on a work order: symptom, site, contact, schedule (CR36)."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE work_orders "
        "ADD COLUMN symptom text, ADD COLUMN site_name text, ADD COLUMN site_address text, "
        "ADD COLUMN contact_name text, ADD COLUMN contact_phone text, "
        "ADD COLUMN scheduled_from timestamptz, ADD COLUMN scheduled_to timestamptz, "
        "ADD COLUMN details_version integer NOT NULL DEFAULT 1, "
        "ADD CONSTRAINT work_orders_symptom_len CHECK "
        "(symptom IS NULL OR char_length(symptom) BETWEEN 5 AND 500), "
        "ADD CONSTRAINT work_orders_site_name_len CHECK "
        "(site_name IS NULL OR char_length(site_name) <= 200), "
        "ADD CONSTRAINT work_orders_site_address_len CHECK "
        "(site_address IS NULL OR char_length(site_address) <= 400), "
        "ADD CONSTRAINT work_orders_contact_name_len CHECK "
        "(contact_name IS NULL OR char_length(contact_name) <= 120), "
        "ADD CONSTRAINT work_orders_contact_phone_len CHECK "
        "(contact_phone IS NULL OR char_length(contact_phone) BETWEEN 7 AND 20), "
        "ADD CONSTRAINT work_orders_schedule_order CHECK "
        "(scheduled_from IS NULL OR scheduled_to IS NULL OR scheduled_from < scheduled_to)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE work_orders "
        "DROP CONSTRAINT IF EXISTS work_orders_schedule_order, "
        "DROP COLUMN IF EXISTS details_version, "
        "DROP COLUMN IF EXISTS scheduled_to, "
        "DROP COLUMN IF EXISTS scheduled_from, "
        "DROP COLUMN IF EXISTS contact_phone, "
        "DROP COLUMN IF EXISTS contact_name, "
        "DROP COLUMN IF EXISTS site_address, "
        "DROP COLUMN IF EXISTS site_name, "
        "DROP COLUMN IF EXISTS symptom"
    )
