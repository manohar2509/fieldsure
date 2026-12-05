-- FieldSure schema v1 (FROZEN at M0). Money in paise, quantities in base units.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id text PRIMARY KEY,
  name text NOT NULL,
  role text NOT NULL CHECK (role IN ('technician','manager','ops')),
  language text NOT NULL DEFAULT 'hi-en'
);

CREATE TABLE clients (
  id text PRIMARY KEY,
  name text NOT NULL,
  preapproval_cap_paise bigint NOT NULL
);

CREATE TABLE contracts (
  id text PRIMARY KEY,
  client_id text NOT NULL REFERENCES clients(id),
  valid_from date NOT NULL,
  valid_to date NOT NULL
);

CREATE TABLE contract_coverage (
  contract_id text NOT NULL REFERENCES contracts(id),
  part_id text NOT NULL,
  covered boolean NOT NULL,
  PRIMARY KEY (contract_id, part_id)
);

CREATE TABLE parts (
  id text PRIMARY KEY,
  name text NOT NULL,
  unit text NOT NULL CHECK (unit IN ('g','pc')),
  unit_price_paise bigint NOT NULL,
  min_qty bigint NOT NULL DEFAULT 1,
  max_qty bigint NOT NULL
);

CREATE TABLE part_aliases (
  alias text PRIMARY KEY,
  part_id text NOT NULL REFERENCES parts(id)
);

CREATE TABLE part_embeddings (
  part_id text PRIMARY KEY REFERENCES parts(id),
  embedding double precision[] NOT NULL
);

CREATE TABLE equipment (
  serial_no text PRIMARY KEY,
  client_id text NOT NULL REFERENCES clients(id),
  contract_id text REFERENCES contracts(id),
  model text NOT NULL
);

CREATE TABLE work_orders (
  id text PRIMARY KEY,
  client_id text NOT NULL REFERENCES clients(id),
  serial_no text NOT NULL REFERENCES equipment(serial_no),
  assigned_to text NOT NULL REFERENCES users(id),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','authorised','completion_review','completed','cancelled')),
  tech_cap_paise bigint NOT NULL DEFAULT 300000
);

CREATE TABLE warehouses (
  id text PRIMARY KEY,
  name text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('van','depot','procurement'))
);

CREATE TABLE inventory (
  warehouse_id text NOT NULL REFERENCES warehouses(id),
  part_id text NOT NULL REFERENCES parts(id),
  on_hand bigint NOT NULL CHECK (on_hand >= 0),
  reserved bigint NOT NULL DEFAULT 0 CHECK (reserved >= 0),
  PRIMARY KEY (warehouse_id, part_id),
  CHECK (reserved <= on_hand)
);

CREATE TABLE stock_mirror (
  warehouse_id text NOT NULL,
  part_id text NOT NULL,
  actual_qty bigint NOT NULL,
  reserved_qty bigint NOT NULL,
  fetched_at timestamptz NOT NULL,
  PRIMARY KEY (warehouse_id, part_id)
);

CREATE TABLE drafts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  work_order_id text NOT NULL REFERENCES work_orders(id),
  kind text NOT NULL CHECK (kind IN ('authorise','complete','cancel','credit_note')),
  version integer NOT NULL DEFAULT 1,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','awaiting_approval','awaiting_confirmation','committed','cancelled','superseded')),
  canonical_hash text NOT NULL,
  body jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE draft_versions (
  draft_id uuid NOT NULL REFERENCES drafts(id),
  version integer NOT NULL,
  canonical_hash text NOT NULL,
  body jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (draft_id, version)
);

CREATE TABLE approvals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id uuid NOT NULL REFERENCES drafts(id),
  version integer NOT NULL,
  canonical_hash text NOT NULL,
  manager_id text NOT NULL REFERENCES users(id),
  decision text NOT NULL CHECK (decision IN ('approved','rejected')),
  superseded boolean NOT NULL DEFAULT false,
  decided_at timestamptz NOT NULL DEFAULT now(),
  note text
);

CREATE TABLE confirmations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  draft_id uuid NOT NULL REFERENCES drafts(id),
  version integer NOT NULL,
  canonical_hash text NOT NULL,
  readback_text text NOT NULL,
  armed_at timestamptz,
  expires_at timestamptz,
  accepted_at timestamptz,
  method text CHECK (method IN ('voice','tap','push_to_talk')),
  closed boolean NOT NULL DEFAULT false
);

CREATE TABLE operations (
  id text PRIMARY KEY,                 -- unique operation id (idempotency key)
  draft_id uuid NOT NULL REFERENCES drafts(id),
  version integer NOT NULL,
  kind text NOT NULL,
  receipt jsonb NOT NULL,
  committed_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE operation_lines (
  operation_id text NOT NULL REFERENCES operations(id),
  line_no integer NOT NULL,
  part_id text NOT NULL REFERENCES parts(id),
  warehouse_id text NOT NULL REFERENCES warehouses(id),
  qty bigint NOT NULL,
  unit_price_paise bigint NOT NULL,
  billable boolean NOT NULL,
  PRIMARY KEY (operation_id, line_no)
);

CREATE TABLE completions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  operation_id text NOT NULL REFERENCES operations(id),
  authorised_operation_id text NOT NULL REFERENCES operations(id),
  discrepancy jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE credit_notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  operation_id text NOT NULL REFERENCES operations(id),
  amount_paise bigint NOT NULL,
  reason text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE outbox (
  id bigserial PRIMARY KEY,
  event_id text NOT NULL UNIQUE,        -- becomes fieldsure_event_id in ERPNext
  work_order_id text NOT NULL,
  seq integer NOT NULL,                 -- order per work order
  kind text NOT NULL,
  payload jsonb NOT NULL,
  status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SYNCED','FAILED')),
  attempts integer NOT NULL DEFAULT 0,
  erp_ref text,
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  synced_at timestamptz
);
CREATE INDEX outbox_pending ON outbox (status, work_order_id, seq);

CREATE TABLE audit_log (
  id bigserial PRIMARY KEY,
  correlation_id text NOT NULL,
  actor text NOT NULL,
  action text NOT NULL,
  detail jsonb NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usage_meter (
  id bigserial PRIMARY KEY,
  session_id text NOT NULL,
  day date NOT NULL DEFAULT current_date,
  audio_in_tokens bigint NOT NULL DEFAULT 0,
  audio_out_tokens bigint NOT NULL DEFAULT 0,
  text_in_tokens bigint NOT NULL DEFAULT 0,
  text_out_tokens bigint NOT NULL DEFAULT 0,
  cost_micro_usd bigint NOT NULL DEFAULT 0
);
