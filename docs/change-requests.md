# Change requests for frozen interfaces

Core hit these while building M1. None is applied. Each needs the owner's approval, because
`schema.sql`, `contracts.py`, `events.py` and `docs/api.md` are frozen.

## 1. Live session and fence storage (schema.sql)

**What:** a table for live sessions (session id, technician id, epoch, started and closed times),
and new columns on `confirmations` for the actor, session id, session epoch, turn generation and
a unique nonce.

**Why:** `docs/architecture.md` section 7 says the session epoch, turn generation and the
confirmation window must be checked at commit, under the same locks as the data. The frozen
schema has nowhere to keep them, so the fences run through an interface with an in-memory
provider (`domain/fences.py`). That is fine on one instance. With more than one Cloud Run
instance a reconnect can land elsewhere, and "one live session per technician" cannot be enforced.

**Needed by:** M2 (confirmation and commit).

## 2. Parts registered per asset and ambiguous aliases (schema.sql)

**What:** an `equipment_parts (serial_no, part_id)` table, and `part_aliases` keyed by
(alias, part_id) instead of alias alone.

**Why:** spec rule R02 and the VRF-05 clarification scenario need one spoken name to map to two
parts (pressure sensor to PT-S and PT-D), limited to the parts registered for the asset. With
`alias` as the primary key, one alias can only point to one part, and there is no per-asset list.
`resolve_part` now treats only exact matches as resolved and asks about anything looser, but it
cannot reproduce the spec scenario.

**Needed by:** M1 demo of the clarification, and M2 rule R02.

## 3. Error codes for rejections that are not in ErrorCode (contracts.py)

**What:** add `ILLEGAL_STATE`, `DUPLICATE_LINE`, `UNKNOWN_LINE` and `UNKNOWN_WAREHOUSE` to
`ErrorCode`, and let `ToolError` carry an optional list of allowed tools.

**Why:** the gate must tell the model "this tool is not allowed in this phase" and the patch
logic needs a few more rejections. Today these live in `domain/results.py` as `DomainRejection`,
which is additive and does not touch the frozen file. Folding them into `ToolError` would give
the voice layer one error type to handle.

**Needed by:** M1 voice wiring (nice to have).

## 4. Rule numbering (contracts.py)

**What:** check `RuleId` against the full spec. `contracts.py` labels R05 as repeat repair, R06 as
stock, R07 as stock sources. Spec section 8 lists R05 as coverage missing or conflicting, R06 as
repeat repair, R07 as available stock.

**Why:** the handover already warns that the numbers must be checked against the spec. Tests and
the trace screen will print these ids, so they should match one source.

**Needed by:** M2 (rules).

## 5. Draft phase is derived, not stored (docs only)

`drafts.status` has six coarse values. The finer phase used by the gate (approved, reading back,
waiting for confirmation) is computed from the draft, its approvals and its confirmations in
`domain/phase.py`. No schema change is needed. `docs/architecture.md` section 5 listed a VALIDATED
phase; validation is a recompute with no stored state, so the gate table uses DRAFTING for it.
