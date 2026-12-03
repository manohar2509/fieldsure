"""Cancellation ledger, work order version, allocations and durable manager FYIs (CR15)."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE work_orders ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0)"
    )
    op.execute("""
        UPDATE work_orders w
        SET version = 1 + sub.op_count
        FROM (
          SELECT d.work_order_id, COUNT(*)::integer AS op_count
          FROM operations o
          JOIN drafts d ON d.id = o.draft_id
          JOIN outbox ob ON ob.event_id = o.id || chr(58) || o.kind
          GROUP BY d.work_order_id
        ) sub
        WHERE w.id = sub.work_order_id
    """)

    op.execute("""
        CREATE TABLE reservation_lines (
          reservation_id text PRIMARY KEY,
          work_order_id text NOT NULL REFERENCES work_orders(id),
          original_operation_id text NOT NULL REFERENCES operations(id),
          original_line_no integer NOT NULL CHECK (original_line_no > 0),
          part_id text NOT NULL REFERENCES parts(id),
          warehouse_id text NOT NULL REFERENCES warehouses(id),
          original_qty bigint NOT NULL CHECK (original_qty > 0),
          remaining_qty bigint NOT NULL CHECK (remaining_qty >= 0),
          issued_qty bigint NOT NULL DEFAULT 0 CHECK (issued_qty >= 0),
          dispatched_qty bigint NOT NULL DEFAULT 0 CHECK (dispatched_qty >= 0),
          reserve boolean NOT NULL,
          rate_paise bigint NOT NULL CHECK (rate_paise >= 0),
          billable boolean NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (original_operation_id, original_line_no),
          CHECK (remaining_qty + issued_qty <= original_qty),
          CHECK (dispatched_qty <= remaining_qty)
        )
    """)

    # Backfill active M2 authorisations from immutable operation/outbox snapshots.
    # Historical seeded repairs (such as OP-WO-4301) have no outbox row and are excluded.
    op.execute("""
        INSERT INTO reservation_lines (
          reservation_id, work_order_id, original_operation_id, original_line_no,
          part_id, warehouse_id, original_qty, remaining_qty, issued_qty, dispatched_qty,
          reserve, rate_paise, billable, created_at
        )
        SELECT
          o.id || chr(58) || ol.line_no,
          d.work_order_id,
          o.id,
          ol.line_no,
          ol.part_id,
          ol.warehouse_id,
          ol.qty,
          ol.qty,
          0,
          0,
          (wh.kind <> 'procurement'),
          ol.unit_price_paise,
          ol.billable,
          o.committed_at
        FROM operations o
        JOIN drafts d ON d.id = o.draft_id
        JOIN outbox ob ON ob.event_id = o.id || chr(58) || 'authorise'
        JOIN operation_lines ol ON ol.operation_id = o.id
        JOIN warehouses wh ON wh.id = ol.warehouse_id
        WHERE o.kind = 'authorise'
    """)

    op.execute("""
        CREATE TABLE cancellation_allocations (
          operation_id text NOT NULL REFERENCES operations(id),
          line_no integer NOT NULL CHECK (line_no > 0),
          reservation_id text NOT NULL REFERENCES reservation_lines(reservation_id),
          qty bigint NOT NULL CHECK (qty > 0),
          physical_release_qty bigint NOT NULL CHECK (physical_release_qty >= 0),
          amount_paise bigint NOT NULL CHECK (amount_paise >= 0),
          reason text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (operation_id, line_no)
        )
    """)

    op.execute("""
        CREATE TABLE cancellation_fyis (
          operation_id text PRIMARY KEY REFERENCES operations(id),
          original_operation_id text NOT NULL REFERENCES operations(id),
          work_order_id text NOT NULL REFERENCES work_orders(id),
          reason text NOT NULL,
          released_paise bigint NOT NULL CHECK (released_paise >= 0),
          remaining_total_paise bigint NOT NULL CHECK (remaining_total_paise >= 0),
          original_manager_id text REFERENCES users(id),
          committed_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE cancellation_fyis")
    op.execute("DROP TABLE cancellation_allocations")
    op.execute("DROP TABLE reservation_lines")
    op.execute("ALTER TABLE work_orders DROP COLUMN version")
