# FieldSure spec v4.2 (digest)

NOTE: this is a digest written to start the build. Replace it with the full "FieldSure v4.2 Final Implementation Spec" exported as Markdown from Claude Docs when you can. Where this digest and the full spec differ, the full spec wins.

## Principles
- Model proposes, server decides. No commit tool.
- Money in integer paise, quantities in integer base units.
- Approval and confirmation bind to (draft_id, version, SHA-256 of canonical draft JSON: sorted keys, no whitespace, integer units).
- Material patch (parts, quantities, source, billable flag) bumps the version and supersedes approvals and confirmation windows. Non-material changes (notes) do not.

## Model tools
get_job_context, resolve_part, apply_draft_patch, validate_draft, choose_option, request_approval, prepare_confirmation, get_operation_status, propose_cancellation, propose_completion, propose_credit_note. Fallback: await_event.

## Error codes
STALE_VERSION, STALE_TURN, STALE_SESSION, NOT_ASSIGNED, UNKNOWN_PART, QTY_OUT_OF_RANGE, NOT_COVERED, REPEAT_REPAIR, INSUFFICIENT_STOCK, TECH_CAP_EXCEEDED, CLIENT_CAP_EXCEEDED, APPROVAL_REQUIRED, APPROVAL_MISMATCH, CONFIRMATION_REQUIRED, CONFIRMATION_EXPIRED, DUPLICATE_OPERATION (returns the existing receipt).

## Rules
R01 assignment, R02 part resolution, R03 quantity bounds, R04 contract coverage, R05 repeat repair within 90 days (flag), R06 stock availability, R07 stock sources (van, depot, procurement), R08 technician cap Rs 3,000 cumulative per visit, R09 client pre-approval cap Rs 8,000, R10 approval and confirmation match, R11 idempotency. Caps are cumulative across all committed operations on the visit plus the new draft.

## Confirmation protocol
Server writes the read-back text. The window arms only after read-back playback completes and the critical fields are present. One fresh "haan confirm" utterance (from the input transcript, not the model's text) within 30 s, or a tap, or push-to-talk. Any change closes the window.

## Commit
One Postgres transaction. Lock order: work order, draft, policy, inventory rows sorted by id, confirmation. Unique operation id. Writes operation, receipt, stock decrements or reservations, outbox rows, audit rows. Retry with the same operation id returns the same receipt.

## Tests
T01 to T24 integrity (stale version, stale turn, replay, duplicate commit, last-unit race, cap boundaries, approval after patch, confirm after patch, cancel then confirm, and so on), T25 to T28 completion and credit note. E01 to E06 ERP failures.
