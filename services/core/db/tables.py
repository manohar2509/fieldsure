"""Table definitions for queries. They mirror schema.sql plus the Alembic revisions.

Queries are written against these objects, not against SQL strings, so a mistyped column name
fails when the module loads and `mypy` and the editor can follow it. The tables are not used to
create the schema: Alembic does that. `tests/integrity/test_tables_match_database.py` compares
this file with the migrated database, so the two cannot drift apart.
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()

_UUID_DEFAULT = sa.text("gen_random_uuid()")
_NOW = sa.text("now()")


def _table(name: str, *columns: sa.Column | sa.PrimaryKeyConstraint) -> sa.Table:
    return sa.Table(name, metadata, *columns)


def _text(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.Text, **kw)


def _int(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.Integer, **kw)


def _bigint(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.BigInteger, **kw)


def _bool(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.Boolean, **kw)


def _ts(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def _json(name: str, **kw) -> sa.Column:
    return sa.Column(name, JSONB, **kw)


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.Uuid(as_uuid=False), **kw)


organizations = _table(
    "organizations",
    _text("id", primary_key=True),
    _text("name", nullable=False),
    _text("slug", nullable=False),
    _json("allowed_domains", nullable=False, server_default=sa.text("'[]'::jsonb")),
    _text("status", nullable=False, server_default=sa.text("'active'")),
    _ts("created_at", nullable=False, server_default=_NOW),
)

users = _table(
    "users",
    _text("id", primary_key=True),
    _text("org_id", nullable=False, server_default=sa.text("'ORG-DEFAULT'")),
    _text("email"),
    _text("name", nullable=False),
    _text("phone"),
    _text("role", nullable=False),
    _text("status", nullable=False, server_default=sa.text("'active'")),
    _text("language", nullable=False, server_default=sa.text("'hi-en'")),
    _text("invited_by"),
    _ts("created_at", nullable=False, server_default=_NOW),
    _ts("last_login_at"),
)

auth_identities = _table(
    "auth_identities",
    _uuid("id", primary_key=True, server_default=sa.text("gen_random_uuid()")),
    _text("user_id", nullable=False),
    _text("provider", nullable=False),
    _text("provider_sub", nullable=False),
    _bool("email_verified", nullable=False, server_default=sa.text("false")),
    _ts("created_at", nullable=False, server_default=_NOW),
)

refresh_sessions = _table(
    "refresh_sessions",
    _uuid("id", primary_key=True, server_default=sa.text("gen_random_uuid()")),
    _text("user_id", nullable=False),
    _text("token_hash", nullable=False),
    _ts("expires_at", nullable=False),
    _ts("revoked_at"),
    _ts("created_at", nullable=False, server_default=_NOW),
)

technician_profiles = _table(
    "technician_profiles",
    _text("user_id", primary_key=True),
    _text("manager_id"),
    _text("van_warehouse_id"),
    _text("depot_warehouse_id"),
    _text("preferred_language", nullable=False, server_default=sa.text("'hi-en'")),
    _bigint("default_tech_cap_paise", nullable=False, server_default=sa.text("300000")),
    _text("employee_code"),
    _text("territory"),
)

manager_profiles = _table(
    "manager_profiles",
    _text("user_id", primary_key=True),
    _bigint("approval_limit_paise"),
    _text("region"),
    _bool("notify_email", nullable=False, server_default=sa.text("true")),
)

clients = _table("clients", _text("id", primary_key=True), _text("name", nullable=False),
                 _bigint("preapproval_cap_paise", nullable=False), _text("gstin"),
                 _text("place_of_supply"))

contracts = _table("contracts", _text("id", primary_key=True), _text("client_id", nullable=False),
                   sa.Column("valid_from", sa.Date, nullable=False),
                   sa.Column("valid_to", sa.Date, nullable=False),
                   _text("tier"))

rate_cards = _table(
    "rate_cards",
    _text("id", primary_key=True),
    _text("name", nullable=False),
    _text("unit", nullable=False),
    _text("service_type", nullable=False),
    _bigint("default_rate_paise", nullable=False),
    _bigint("cost_paise", nullable=False, server_default=sa.text("0")),
    _int("min_qty", nullable=False, server_default=sa.text("1")),
    _int("max_qty", nullable=False, server_default=sa.text("24")),
    _bool("active", nullable=False, server_default=sa.true()),
)

rate_card_rates = _table(
    "rate_card_rates",
    _text("service_id", primary_key=True),
    _text("scope_key", primary_key=True),
    _text("tier"),
    _text("client_id"),
    _bigint("rate_paise", nullable=False),
)

contract_coverage = _table(
    "contract_coverage", _text("contract_id", primary_key=True),
    _text("part_id", primary_key=True), _bool("covered", nullable=False))

parts = _table("parts", _text("id", primary_key=True), _text("name", nullable=False),
               _text("unit", nullable=False), _bigint("unit_price_paise", nullable=False),
               _bigint("min_qty", nullable=False), _bigint("max_qty", nullable=False),
               # Procurement (CR37): lead time range in days and cost to FieldSure per base unit.
               _int("lead_time_days_min"), _int("lead_time_days_max"),
               _bigint("purchase_cost_paise"))

part_aliases = _table("part_aliases", _text("alias", primary_key=True),
                      _text("part_id", primary_key=True))

part_embeddings = _table("part_embeddings", _text("part_id", primary_key=True),
                         sa.Column("embedding", sa.ARRAY(sa.Float), nullable=False))

equipment = _table("equipment", _text("serial_no", primary_key=True),
                   _text("client_id", nullable=False), _text("contract_id"),
                   _text("model", nullable=False))

equipment_parts = _table("equipment_parts", _text("serial_no", primary_key=True),
                         _text("part_id", primary_key=True))

work_orders = _table("work_orders", _text("id", primary_key=True),
                     _text("client_id", nullable=False), _text("serial_no", nullable=False),
                     _text("assigned_to"), _text("status", nullable=False),
                     _bigint("tech_cap_paise", nullable=False),
                     _int("version", nullable=False, server_default=sa.text("1")),
                     _text("idempotency_key"),
                     _text("priority", nullable=False, server_default=sa.text("'normal'")),
                     _text("notes"),
                     _text("created_by"),
                     _ts("created_at", nullable=False, server_default=_NOW),
                     # Job detail (CR36). Never read by rules, pricing or the draft hash.
                     _text("symptom"), _text("site_name"), _text("site_address"),
                     _text("contact_name"), _text("contact_phone"),
                     _ts("scheduled_from"), _ts("scheduled_to"),
                     _int("details_version", nullable=False, server_default=sa.text("1")))

warehouses = _table("warehouses", _text("id", primary_key=True), _text("name", nullable=False),
                    _text("kind", nullable=False))

inventory = _table("inventory", _text("warehouse_id", primary_key=True),
                   _text("part_id", primary_key=True), _bigint("on_hand", nullable=False),
                   _bigint("reserved", nullable=False))

stock_mirror = _table("stock_mirror", _text("warehouse_id", primary_key=True),
                      _text("part_id", primary_key=True), _bigint("actual_qty", nullable=False),
                      _bigint("reserved_qty", nullable=False), _ts("fetched_at", nullable=False))

drafts = _table("drafts", _uuid("id", primary_key=True, server_default=_UUID_DEFAULT),
                _text("work_order_id", nullable=False), _text("kind", nullable=False),
                _int("version", nullable=False), _text("status", nullable=False),
                _text("canonical_hash", nullable=False), _json("body", nullable=False),
                _ts("created_at", nullable=False, server_default=_NOW))

draft_versions = _table("draft_versions", _uuid("draft_id", primary_key=True),
                        _int("version", primary_key=True), _text("canonical_hash", nullable=False),
                        _json("body", nullable=False),
                        _ts("created_at", nullable=False, server_default=_NOW))

approvals = _table("approvals", _uuid("id", primary_key=True, server_default=_UUID_DEFAULT),
                   _uuid("draft_id", nullable=False), _int("version", nullable=False),
                   _text("canonical_hash", nullable=False), _text("manager_id", nullable=False),
                   _text("decision", nullable=False),
                   _bool("superseded", nullable=False, server_default=sa.false()),
                   _ts("decided_at", nullable=False, server_default=_NOW), _text("note"))

confirmations = _table(
    "confirmations", _uuid("id", primary_key=True, server_default=_UUID_DEFAULT),
    _uuid("draft_id", nullable=False), _int("version", nullable=False),
    _text("canonical_hash", nullable=False), _text("readback_text", nullable=False),
    _ts("armed_at"), _ts("expires_at"), _ts("accepted_at"), _text("method"),
    _bool("closed", nullable=False, server_default=sa.false()),
    _text("actor_id"), _text("session_id"), _int("session_epoch"), _int("turn"),
    _text("nonce"))

operations = _table("operations", _text("id", primary_key=True),
                    _uuid("draft_id", nullable=False), _int("version", nullable=False),
                    _text("kind", nullable=False), _json("receipt", nullable=False),
                    _ts("committed_at", nullable=False, server_default=_NOW))

operation_lines = _table(
    "operation_lines", _text("operation_id", primary_key=True),
    _int("line_no", primary_key=True), _text("part_id", nullable=False),
    _text("warehouse_id", nullable=False), _bigint("qty", nullable=False),
    _bigint("unit_price_paise", nullable=False), _bool("billable", nullable=False),
    _text("line_kind", nullable=False, server_default=sa.text("'part'")))

completions = _table("completions", _uuid("id", primary_key=True, server_default=_UUID_DEFAULT),
                     _text("operation_id", nullable=False),
                     _text("authorised_operation_id", nullable=False), _json("discrepancy"),
                     _ts("created_at", nullable=False, server_default=_NOW))

credit_notes = _table("credit_notes", _uuid("id", primary_key=True, server_default=_UUID_DEFAULT),
                      _text("operation_id", nullable=False),
                      _bigint("amount_paise", nullable=False), _text("reason", nullable=False),
                      _ts("created_at", nullable=False, server_default=_NOW))

invoices = _table(
    "invoices", _text("work_order_id", primary_key=True), _text("operation_id", nullable=False),
    _text("mode", nullable=False), _text("state", nullable=False),
    _bigint("subtotal_paise", nullable=False), _int("tax_rate_bp", nullable=False),
    _bigint("tax_paise", nullable=False), _bigint("total_paise", nullable=False),
    _text("gstin"), _text("place_of_supply"), _text("erp_doctype", nullable=False),
    _text("erp_name", nullable=False), _text("reviewed_by"), _ts("reviewed_at"),
    _ts("erp_checked_at"), _ts("created_at", nullable=False, server_default=_NOW),
    _ts("updated_at", nullable=False, server_default=_NOW))

outbox = _table("outbox", _bigint("id", primary_key=True, autoincrement=True),
                _text("event_id", nullable=False, unique=True),
                _text("work_order_id", nullable=False), _int("seq", nullable=False),
                _text("kind", nullable=False), _json("payload", nullable=False),
                _text("status", nullable=False, server_default="PENDING"),
                _int("attempts", nullable=False, server_default=sa.text("0")),
                _text("erp_ref"), _text("last_error"),
                _ts("created_at", nullable=False, server_default=_NOW), _ts("synced_at"))

audit_log = _table("audit_log", _bigint("id", primary_key=True, autoincrement=True),
                   _text("correlation_id", nullable=False), _text("actor", nullable=False),
                   _text("action", nullable=False), _json("detail", nullable=False),
                   _ts("at", nullable=False, server_default=_NOW))

usage_meter = _table(
    "usage_meter", _bigint("id", primary_key=True, autoincrement=True),
    _text("session_id", nullable=False),
    sa.Column("day", sa.Date, nullable=False, server_default=sa.text("current_date")),
    _bigint("audio_in_tokens", nullable=False), _bigint("audio_out_tokens", nullable=False),
    _bigint("text_in_tokens", nullable=False), _bigint("text_out_tokens", nullable=False),
    _bigint("cost_micro_usd", nullable=False))

live_sessions = _table("live_sessions", _text("id", primary_key=True),
                       _text("user_id", nullable=False), _int("epoch", nullable=False),
                       _int("turn", nullable=False, server_default=sa.text("0")),
                       _ts("started_at", nullable=False, server_default=_NOW), _ts("closed_at"))

voice_conversations = _table(
    "voice_conversations", _text("id", primary_key=True), _text("namespace", nullable=False),
    _text("work_order_id", nullable=False), _text("actor_id", nullable=False),
    _text("owner_session_id"), _ts("created_at", nullable=False, server_default=_NOW),
    _ts("updated_at", nullable=False, server_default=_NOW),
    _text("adk_session_id", nullable=False),
    _int("generation", nullable=False, server_default=sa.text("1")),
    _bool("drained", nullable=False, server_default=sa.text("false")),
    _text("provider_handle"), _int("handle_sequence", nullable=False, server_default=sa.text("0")),
    _text("config_hash"), _ts("checkpoint_at"))

voice_connections = _table(
    "voice_connections", _text("session_id", primary_key=True),
    _text("conversation_id", nullable=False), _ts("released_at"),
    _text("adk_session_id", nullable=False),
    _int("generation", nullable=False, server_default=sa.text("1")))

reservation_lines = _table(
    "reservation_lines",
    _text("reservation_id", primary_key=True),
    _text("work_order_id", nullable=False),
    _text("original_operation_id", nullable=False),
    _int("original_line_no", nullable=False),
    _text("part_id", nullable=False),
    _text("warehouse_id", nullable=False),
    _bigint("original_qty", nullable=False),
    _bigint("remaining_qty", nullable=False),
    _bigint("issued_qty", nullable=False, server_default=sa.text("0")),
    _bigint("dispatched_qty", nullable=False, server_default=sa.text("0")),
    _bool("reserve", nullable=False),
    _bigint("rate_paise", nullable=False),
    _bool("billable", nullable=False),
    _ts("created_at", nullable=False, server_default=_NOW),
    # Procurement lines only (CR37). The server owns these; never the model or the technician.
    _text("fulfilment"), _int("eta_days_min"), _int("eta_days_max"),
    _bigint("purchase_cost_paise"), _ts("received_at"), _text("received_by"),
    _text("received_via"),
)

cancellation_allocations = _table(
    "cancellation_allocations",
    _text("operation_id", primary_key=True),
    _int("line_no", primary_key=True),
    _text("reservation_id", nullable=False),
    _bigint("qty", nullable=False),
    _bigint("physical_release_qty", nullable=False),
    _bigint("amount_paise", nullable=False),
    _text("reason", nullable=False),
    _ts("created_at", nullable=False, server_default=_NOW),
)

cancellation_fyis = _table(
    "cancellation_fyis",
    _text("operation_id", primary_key=True),
    _text("original_operation_id", nullable=False),
    _text("work_order_id", nullable=False),
    _text("reason", nullable=False),
    _bigint("released_paise", nullable=False),
    _bigint("remaining_total_paise", nullable=False),
    _text("original_manager_id"),
    _ts("committed_at", nullable=False, server_default=_NOW),
)

work_order_turns = _table(
    "work_order_turns",
    _uuid("id", primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("seq", sa.BigInteger, sa.Identity(always=True)),
    _text("work_order_id", nullable=False),
    _text("actor_id"),
    _text("speaker", nullable=False),
    _text("text", nullable=False),
    _ts("created_at", nullable=False, server_default=_NOW),
)

# Service report (CR40). Plain data for the customer document; no rule or price reads it.
service_reports = _table(
    "service_reports",
    _text("work_order_id", primary_key=True),
    _text("notes", nullable=False, server_default=sa.text("''")),
    _int("version", nullable=False, server_default=sa.text("1")),
    _text("updated_by"),
    _ts("updated_at", nullable=False, server_default=_NOW),
    _text("signed_name"), _text("signature_kind"), _text("signature_data"),
    _ts("signed_at"), _text("signed_recorded_by"),
)

report_photos = _table(
    "report_photos",
    _text("id", primary_key=True),
    _text("work_order_id", nullable=False),
    _text("kind", nullable=False),
    _text("content_type", nullable=False),
    _int("size_bytes", nullable=False),
    _text("sha256", nullable=False),
    _text("storage_key", nullable=False),
    _text("uploaded_by", nullable=False),
    _ts("created_at", nullable=False, server_default=_NOW),
    _ts("retain_until", nullable=False),
    _ts("purged_at"),
)

report_links = _table(
    "report_links",
    _text("id", primary_key=True),
    _text("work_order_id", nullable=False),
    _text("token_hash", nullable=False),
    _text("created_by", nullable=False),
    _ts("created_at", nullable=False, server_default=_NOW),
    _ts("expires_at", nullable=False),
    _ts("revoked_at"), _text("revoked_by"),
)
