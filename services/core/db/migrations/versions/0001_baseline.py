"""Baseline: apply the frozen schema.sql.

The migration reads schema.sql so the frozen file stays the single source of
truth. Later schema changes need the owner's approval and a new revision.

Revision ID: 0001
Revises:
"""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_SQL = (Path(__file__).resolve().parents[2] / "schema.sql").read_text()

# Reverse dependency order. Downgrade drops our tables only, never the schema.
TABLES = [
    "usage_meter", "audit_log", "outbox", "credit_notes", "completions",
    "operation_lines", "operations", "confirmations", "approvals",
    "draft_versions", "drafts", "stock_mirror", "inventory", "warehouses",
    "work_orders", "equipment", "part_embeddings", "part_aliases", "parts",
    "contract_coverage", "contracts", "clients", "users",
]


def upgrade() -> None:
    bind = op.get_bind()
    # docker compose can apply schema.sql at database creation. Do not apply it twice.
    if bind.exec_driver_sql("SELECT to_regclass('public.users')").scalar() is not None:
        return
    bind.exec_driver_sql(SCHEMA_SQL)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
