# M3 cancellation contract proposal

Status: change requests 15 and 16 approved explicitly by the owner on 3 December
2026. Implemented and merged in commit `6b8e666` (tests green on 4 Dec 2026); this
contract alone does not certify live ERP acceptance, which is still open.
M2 was merged and pushed to main at `dcd8912`; M3 starts on
`codex/m3-integration`. Live M2 acceptance remains open.

## Safety and operation identity

Cancellation is a new draft and compensation operation against one original
authorisation. It never edits the original receipt. The initial proposal releases
nothing. Confirmation uses the existing server read-back, playback/turn/session
fences and stable `OP-<draft UUID>` operation ID. There is no model commit tool.

Store a work-order version, incremented by committed authorisation/cancellation.
Check the caller's expected version under the work-order lock. One initial
authorisation per job remains the MVP boundary. A proposal after a committed
cancellation gets a new draft and operation ID. A correction to an uncommitted
cancellation replaces its selection, bumps its version only for material changes
and supersedes open confirmation windows. Never silently update stale revisions.

Add a reservation entitlement ledger keyed by a deterministic reservation ID and
unique original `(operation_id, line_no)`. Record original quantity, remaining
unissued quantity, issued quantity, dispatched quantity and whether physical stock
was reserved. Dispatched quantity is a subset of remaining quantity. Enforce
nonnegative integers, `remaining + issued <= original`, and `dispatched <= remaining`.
Cancellable quantity is `remaining - dispatched`. Existing M2 active receipts need
a migration/backfill from their immutable operation/outbox snapshots; historical
seeded repairs must not be treated as active reservations.

Record immutable cancellation allocations linking each compensation operation to
its original ledger line and released quantity. Do not infer entitlement from an
aggregate inventory balance. Procurement has financial entitlement but no physical
reservation; cancelling it cannot release warehouse stock or claim a purchase was
cancelled.

## Frozen Core contract changes (request 15)

Extend `ProposeCancellation`, keeping its existing `ctx` and `part_ids`, with:

- `original_operation_id`: required source receipt/operation ID.
- `expected_work_order_version`: required positive strict integer from job context.
- `quantities`: optional mapping of selected part IDs to positive strict integer
  base-unit quantities. Omitted quantity means all cancellable quantity of that
  selected original line. Reject extra keys, duplicate/unknown selections and zero,
  negative, boolean or fractional quantities.
- `reason`: `CUSTOMER_DECLINED` for M3.

The MVP original authorisation has one line per part. Resolve all original line
numbers, ledger IDs, sources, rates and coverage on the server. A model cannot
supply money or claim that stock is unused. Both original draft revision in `ctx`
and work-order revision are checked; editing a cancellation uses its current draft
revision. Allow `propose_cancellation` through editing/read-back phases only when
the current draft is a cancellation. Generic authorisation patching must not bypass
this path. Part resolution can run after commit without permitting authorisation
amendments.

Extend `DraftBody` with optional `cancellation` metadata containing original
operation ID, expected work-order version, reason and sorted selections
`{original_line_no, reservation_id, qty}`. For cancel drafts, canonical hashing
includes this metadata, original-price released lines and the remaining estimate.
Keep authorisation canonical bytes/hashes unchanged when cancellation metadata is
absent; reject cancellation metadata on non-cancel bodies and missing metadata on
cancel bodies. Mutable notes remain non-material; cancellation reason is material.

Extend `Receipt` additively with optional `original_operation_id`,
`released_paise` and `remaining_total_paise`. Preserve `total_paise` as the sum of
this operation's line amounts; for cancellation that is released authorisation
value, not a refund or invoice credit. `remaining_total_paise` is the revised
customer estimate. Use outcome `LINES_CANCELLED` in commit/status/receipt views.
Existing authorisation receipts still parse unchanged.

Add `Event.CANCELLATION_FYI = "cancellation.fyi"`. Its data includes operation ID,
original operation ID, reason, released value, remaining estimate and original
manager ID if present. Publish it atomically with the compensation commit and
show it to authorized manager/ops readers. This is an FYI, not an approval request.
Document the additive view/event semantics in frozen `docs/api.md`; no new REST
mutation or browser playback message is required by this contract.

Unfrozen view models expose work-order version, source operation, remaining
entitlements and revised estimate to Voice/Web. The existing guarded proposal,
prepare-confirmation and tap/voice confirmation paths are reused.

## Validation, transaction and receipt

Use immutable original prices, never current catalogue prices. Cancel validation
checks assigned technician, authorised work order, exact original operation and
ledger identities, expected revision and unused/undispatched remaining quantities.
It does not require repeat-repair or spending-cap approval for a reduction.
Changes in original entitlement/revision invalidate the prepared cancellation.

Reuse the lock order: active live session, work order, draft, policy/ledger guards,
sorted inventory/reservation rows, confirmation. All cancellation writers follow
the same order. Check an existing operation before new eligibility checks so an
exact retry returns its immutable receipt. Conflicting retries fail closed.

In one transaction, consume fresh confirmation, conditionally reduce ledger and
physical reserved quantities, leave on-hand unchanged, insert compensation lines
and receipt, increment work-order version, record `CUSTOMER_DECLINED`, publish FYI
and insert one ordered outbox snapshot. Any failure rolls everything back. Visit
cap projection subtracts only committed cancellation value. Issued/dispatched
quantities retain their charges; this path cannot create a credit note.

Server-written localized read-back identifies cancellation, exact quantities,
released value and remaining estimate. Playback checks must include the operation
and critical quantities/value; existing nonce, fresh-utterance and 30-second rules
continue to apply. Show the same values on the recovery/tap card.

## Immutable Worker snapshot

Keep schema 1 `authorise` payload compatibility. Add schema 2 `cancel` with the
existing identity/sequence/work-order/draft/confirmation envelope and:

- Original operation/event IDs and prior cancellation event ID when relevant.
- Releases with reservation ID, original line number, original reservation event
  key, part/unit/source, physical reserve flag, cancellation quantity and absolute
  `expected_qty`/`remaining_qty` targets, plus explicit retained `issued_qty`.
  Financial before/after quantity equals the corresponding unissued target plus
  issued quantity. The released quantity must match both physical and financial
  deltas; issued charges do not disappear.
- Complete original-price remaining lines before and after this compensation,
  released value, revised total and reason.

The dispatcher validates identities/totals before external writes. Resolve original
ERP references from stable event keys or the original synced outbox result, never
from mutable Core business tables. Only a synced predecessor permits delivery.
Use stable per-release, quotation and visit-note step keys. ERP writes form an
ordered resumable saga, not a multi-record ERP transaction.

## Frozen ERP adapter additions (request 16)

Keep the legacy full-release signature. Add these methods, implemented by fake and
ERPNext adapters, with equivalent strict integer and identity checks:

```python
release_quantity(
    event_id: str, reservation: ErpRef, expected_qty: int, remaining_qty: int,
    *, part_id: str, warehouse_id: str, original_event_id: str,
) -> ErpRef

amend_quotation(
    event_id: str, quotation: ErpRef, work_order_id: str, lines: list[dict],
    *, client_id: str, original_event_id: str, expected_lines: list[dict],
) -> ErpRef
```

`expected_lines` and `lines` describe the full before/after quotation item state,
not quantity deltas. Compare item/quantity/currency/price/customer identity, not
only totals. Original authorisation quotations contain billable lines; a later
zero-charge hero quotation may retain the remaining covered sensor at zero price.
Reject unexpected submitted/linked/edited quotation states. Stable lookup keys
must resolve the intended original document, not an unrelated document of the same
type.

For native ERPNext (v16 on the live site, v15 on the local fallback), read the exact Stock Reservation Entry and validate
submitted, quantity-based, unused/undispatched state, item/warehouse/event identity
and expected quantity. Partial release sets absolute `reserved_qty`; full release
cancels the entry (`docstatus=2`) rather than setting an invalid zero quantity.
Quote amendment replaces the complete item list on the original draft quotation.
Pass the read `modified` timestamp to native save to detect intervening ERP edits.

Each update preserves the original `fieldsure_event_id` and writes an atomic
`fieldsure_last_event_id` marker with its state change. This requires a custom
Data field with `allow_on_submit` and suitable write permission on Stock
Reservation Entry and Quotation. The marker is deliberately **not unique**: it
holds only the latest event id of one document, and the adapter only ever reads it
from the document it already fetched by name, never searches by it. Uniqueness
belongs on `fieldsure_event_id` (the creation id), which is what lookup-before-create
relies on. A unique marker would add nothing and could reject a valid write when two
documents legitimately carry the same event id. A retry succeeds only when its marker and exact
target state agree; unexpected state/marker is a visible conflict. Never decrement
the current ERP quantity on retry. Lost replies are retried through lookup/state
verification. Do not silently overwrite changes made directly in ERP.

Native behavior was reviewed against
[Frappe v15 REST updates (reviewed source; v16 behaves the same in the live gate)](https://github.com/frappe/frappe/blob/version-15/frappe/api/v1.py),
[Frappe document saving](https://github.com/frappe/frappe/blob/version-15/frappe/model/document.py)
and [ERPNext v15 reservation code](https://github.com/frappe/erpnext/blob/version-15/erpnext/stock/doctype/stock_reservation_entry/stock_reservation_entry.py).
The live gate (runbook, "Live ERP acceptance gate") has since run on ERPNext 16.60 (live) and 15.128 (local fallback); both pass.
No custom field or live ERP record has been created by this design work.

Explicit live limits: submitted/ordered quotations and removing every remaining
quotation item have no agreed native compensation semantics yet. Fail visibly
instead of creating dummy items or claiming ERP sync succeeded. Missing event-marker
fields/permissions also fail closed. Native ERP release refuses a consumed or
picked reservation entry; local accounting can retain issued charges while
cancelling an unused portion, but that does not prove the deployed ERP can perform
the matching adjustment. Standard `modified` guards cannot defend
against arbitrary direct SQL that bypasses ERP validation. Cloud/ERP provisioning
and deployment are separate owner actions, not approved by requests 15/16.

## Implementation and acceptance

Core owns ledger/migration, proposal, validation/read-back, atomic commit and views.
Voice owns cancellation tool exposure and runtime quantity verification, using
server-captured current-turn phrases; ambiguity returns clarification. Worker owns
schema-2 parsing, ERP compensation and failure recovery. Web owns selection/reason,
revised read-back, compensation receipt, revised estimate and manager FYI. Keep
branches isolated and integrate in that order after shared contracts are approved.

Required tests include T12 full/partial gas cancellation with sensor retained and
on-hand unchanged; T21 retries, changed payload and over-release; concurrent
cancellations/stale work-order revision; wrong original IDs; issued/dispatched
stock refusal; confirmation expiry/session replacement; correction versus commit
in both lock orders; transaction rollback; immutable original pricing; and budget
release only on committed compensation. Worker tests cover original-event ordering,
absolute targets, timeout after save, partial multi-step failure, unexpected ERP
edits and schema-1 compatibility. Live acceptance remains distinct from mocks.

The original T/E case mapping and remaining M2 live gate stay in
`M2-M3-HANDOFF.md`. Completion, stock issue, invoices and financial credit notes
remain M4. Numeric speech fixes and pure cancellation policy can proceed without
editing frozen files while this proposal is reviewed.
