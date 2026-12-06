# Enterprise job flow: retrospective and target design (6 Dec 2026)

Status: proposal for owner decision. Nothing here is built. Frozen files named below need change requests first.

## 1. Retrospective: what is right, what is wrong

Right and worth keeping: server decides, versioned drafts, hash-bound approvals, server read-back and confirm, one commit transaction, outbox with lookup-before-create, role separation. These are the product's moat. Do not weaken them.

Flaws found by reading the code (each checked in the file named):

| # | Flaw | Evidence | Effect |
|---|---|---|---|
| F1 | A work order is a bare row: client, asset, technician, status, cap. No complaint, site, contact, schedule, priority, notes | `schema.sql:57` | Technician and manager lack the context a real job needs; nothing to print |
| F2 | Only catalog parts can be lines. No labour, visit, consumable or free-text line | `contracts.py:77` DraftLine has `part_id` only | The invoice cannot match what the customer is really charged |
| F3 | The receipt is an internal status panel. No customer, asset, date, tax, signature, PDF or share link | `contracts.py:254`, `ReceiptPanel.tsx` | Nothing to hand a customer; weak for audit |
| F4 | The ERP invoice is not linked to the Sales Order or Quotation | `erpnext.py:504`, `create_invoice` items carry no `sales_order` | The Sales Order stays open in ERP after completion; ERP reports show open demand and unbilled orders |
| F5 | The Maintenance Visit is created once at authorise as "Partially Completed" and never updated on completion | `dispatcher.py:129` vs `complete()` | ERP says the visit is still partial after the job is done |
| F6 | The invoice is submitted (`docstatus 1`) straight from a technician's voice commit | `erpnext.py:520` | No finance review step, no draft stage, no way to hold a disputed invoice. Fine for a demo; not for an enterprise |
| F7 | No tax or GSTIN on the invoice; site defaults only | `ERP_*` env | Not valid for a registered customer |
| F8 | No customer sign-off or proof of work | schema | Disputes cannot be settled |
| F9 | No per-job timeline for Ops or the customer | `ActionTimeline` is per technician view | Hard to answer "what happened on this job" |
| F10 | Payment is outside the system | no Payment Entry | Receipt is not "paid"; "receipt" is ambiguous (see 3) |

My earlier answer said the receipt "is an internal panel". True. It also called the catalog "five parts"; that is the seed only. A real catalog comes from ERP Items, which is an open design question (section 5).

## 2. Principles for the target flow

1. Every number a customer sees is computed by the server and bound to a version and hash, as today. New line kinds must obey the same rule.
2. The model never prices labour. A rate card (per contract and per client) prices it. The technician states hours or visits; the server prices them.
3. One job, one ledger of documents: Work Order, Authorisation, Completion, Invoice, Credit Note, each linked to the previous one, in FieldSure and in ERP.
4. Customer-facing documents are generated from the committed snapshot only, never from live data, so they can be reproduced byte for byte.
5. Finance review sits between technician commit and a submitted invoice when the owner turns it on.

## 3. Target flow (customer and enterprise)

1. **Intake (Ops or API):** work order with client, site, contact, asset, symptom, priority, scheduled window, SLA due time, contract. Customer contact gets an optional "technician on the way" message.
2. **Technician:** sees the full job card. Speaks parts and labour. Server prices each line from the catalog and rate card, applies contract coverage, shows the customer charge.
3. **Authorise (as today):** rules, manager when needed, read-back, confirm, commit. Output: Authorisation Receipt (internal) plus an optional customer estimate (PDF/link).
4. **Work done:** technician records start and end time, work notes, photos, and the customer's sign-off (name plus tap or drawn signature). Completion draft carries these. Discrepancy rule R10 stays.
5. **Completion commit:** stock issue, then a Sales Invoice linked to the Sales Order, then the visit updated to Completed. Invoice mode is a setting: `auto-submit` (today) or `draft for finance`.
6. **Customer documents:** Service Report (what was done, parts, labour, times, sign-off) and Invoice or Tax Invoice (from ERP). Delivered by link; email or WhatsApp if the owner wants it.
7. **After sale:** credit note and cancellation as today, linked back to the invoice. Payment status read from ERP and shown read-only on the job.
8. **Ops view:** one timeline per job: created, assigned, authorised, approved, completed, invoiced, paid, with who and when, and every ERP document name.

## 4. Build slices (each independent, each with tests, in this order)

| Slice | Content | Frozen files | Decision needed |
|---|---|---|---|
| S1 | ERP correctness: link invoice to Sales Order and Quotation, update Maintenance Visit on completion, close the Sales Order. Adapter only | none (`erpnext.py`, `dispatcher.py`) | none; this is a bug fix |
| S2 | Job detail fields (symptom, site, contact, schedule, priority, notes) and screens | `schema.sql`, `docs/api.md` (CR) | which fields are mandatory |
| S3 | Labour and service lines with a rate card, priced by the server, read back and confirmed like parts | `contracts.py`, `schema.sql`, `events.py` (CR) | rate card owner and rounding |
| S4 | Service Report: sign-off, notes, photos stored in a bucket, printable report and link | `schema.sql`, `api.md` (CR) | storage and retention of photos |
| S5 | Invoice mode (auto or finance-reviewed), tax and GSTIN fields, payment status read-back | adapter, `api.md` (CR) | GST treatment, who reviews invoices |
| S6 | Per-job timeline for Ops and the customer link | `api.md` (CR) | what the customer may see |

S1 should go first: it fixes real ERP inconsistencies and needs no approval from you beyond "go".

## 5. Open questions for the owner

1. Is the "receipt" the customer receives a service report, a tax invoice, or a payment receipt? I recommend a Service Report plus the ERP invoice; payment receipt only when payment is tracked.
2. Where does the part and rate catalog live: FieldSure seed, or read from ERP Items? Recommend ERP as the source and a nightly mirror.
3. Is invoice review by finance required for the demo and for production?
4. Photos and signatures: allowed to store customer data (retention and deletion policy)? Synthetic data only applies today.
5. Customer notifications: email only, or WhatsApp too?

## 6. Risks to design out

- Labour added by voice is a new way for the model to misstate money. Mitigation: model supplies only hours; server prices; read-back says the amount; hash covers it.
- Photos and signatures are personal data. Keep them out of the outbox payload; store references only.
- A linked invoice makes completion depend on the Sales Order existing. If the order is missing, completion must fail loudly with a retry, never create an unlinked invoice.
- Changing `docstatus` policy changes ledger behaviour: test on the live gate before staging.

## 7. Parts sourcing after approval: van, depot, procurement (checked 6 Dec 2026)

### What the code does today
| Source | At commit (FieldSure) | At commit (ERP, outbox) | At completion |
|---|---|---|---|
| Van | `inventory.reserved` raised on the van (`commit.py:188`); reservation line `reserve=true` | Stock Reservation Entry on the van warehouse, under the work order's Sales Order | Stock issued from the van (Material Issue), invoice raised |
| Depot | Reserved on the depot, not the van | Reservation on the depot warehouse | Stock issued **from the depot**, though the technician must have physically brought it to the job |
| Procurement | Nothing reserved; line saved with `reserve=false` | **Nothing.** The worker records `unsupported_procurement` and skips the line (`dispatcher.py:116,153,235`) | No stock issue; the invoice still bills the line; completion checks skip procurement (`validation.py:328`) |

### Gaps (each verified in code)
- **G1 Depot has no movement.** There is no Material Transfer depot to van. `dispatched_qty` exists in the schema and is read by cancellation, but nothing ever sets it. The ERP stock of the van and depot is therefore wrong after a job: the depot is debited, the van never gets the part.
- **G2 Procurement is invisible to ERP.** No Material Request, Purchase Order or Purchase Receipt. Nobody in purchasing learns a part is needed. The "2 days" is only the warehouse name.
- **G3 No fulfilment state.** A work order is `open, authorised, completion_review, completed, cancelled`. There is no "waiting for part", "part collected" or "part received". Completion can be committed for a procurement line that never arrived, and the invoice then bills a part nobody supplied.
- **G4 No second visit.** A part that arrives in two days means a second visit, but the model has one authorise and one complete per work order.
- **G5 No split across sources.** A part can appear once on a draft (`DUPLICATE_LINE`), so 2 units cannot be taken as 1 from the van and 1 from the depot.
- **G6 Source change after approval.** The approval hash covers `warehouse_id`, so changing source after approval voids it and asks the manager again. That is correct and safe, but nothing tells the technician why.
- **G7 ERP can refuse after FieldSure committed.** FieldSure reserves first and the ERP reservation runs later. If ERP stock is short, the delivery FAILs and blocks later rows of that work order. Ops can see and retry it (CR33), but the technician was already told it is saved.
- **G8 Cancellation and procurement.** Cancelling a procurement line releases nothing (`reserve=false`), so a purchase request that does not exist cannot be cancelled either. Once G2 is fixed, cancellation must also cancel or return the purchase.

### Target behaviour
Per line, a fulfilment state that the server owns:

- Van: `reserved` then `issued` at completion. No change.
- Depot: `reserved` (depot) then `collected` (Material Transfer depot to van, posted when the technician confirms pick-up by voice or tap) then `issued` from the van. `dispatched_qty` advances at pick-up. The reservation moves with the part.
- Procurement: `requested` (Material Request in ERP, linked to the work order, with the supplier lead time as ETA) then `ordered` then `received` (Purchase Receipt into the depot or van, posted by Ops or by the ERP) then `collected`, then `issued`. The work order shows "waiting for part". The technician and manager are notified when it is received. Completion for that line is refused until `received`.
- Split lines: allow one part from more than one source, each with its own state.
- A job with a pending procurement line can be completed in two visits: visit 1 authorises and records work done, visit 2 completes after the part arrives. Needs a decision (open question below).
- The read-back says the source in plain words ("from your van", "from Madhapur depot, you collect it", "ordered, about 2 days").
- When ERP refuses a reservation after commit, the technician and Ops see "stock changed, choose another source" and the line returns to drafting through a normal new version, never a silent fix.

### Build slices added by this review
| Slice | Content | Frozen files |
|---|---|---|
| S1b | Procurement: Material Request in ERP, status read-back, block completion until received | `schema.sql` (fulfilment state), `events.py`, `base.py` (new adapter methods), `api.md` (CR) |
| S1c | Depot: Material Transfer on pick-up, advance `dispatched_qty`, correct van and depot stock | `base.py`, `api.md` (CR) |
| S1d | Split sources and the plain-language read-back for each source | `contracts.py` (CR) |
| S1e | ERP-refused reservation: technician-visible recovery | none |

S1 (invoice and visit linking) stays first and independent. S1b to S1e come before S2 to S6 because they decide whether stock and invoices are right at all.

### Open questions for the owner
1. Does a procurement line allow a second visit, or must the work order wait before it can be completed?
2. Who confirms receipt of a procured part: Ops, the depot keeper, or the ERP Purchase Receipt alone?
3. Does the technician confirm depot pick-up by voice, by tap, or both?
4. Is the supplier lead time a fixed number per part, or read from ERP?
5. Should procurement cost enter the manager's approval (cost to FieldSure, not the customer)?


## 8. S1 built (6 Dec 2026, branch `claude/erp-s1-links`)

- The Sales Invoice line now carries `sales_order` and `so_detail` for the work order's Sales Order line, when that line exists and covers the whole quantity. A line above the order quantity is billed unlinked, because ERPNext refuses to bill more than the order and a refused invoice would block the work order.
- Completion now also creates a Maintenance Visit marked "Fully Completed" (event id `<event>:visit`), next to the visit made at authorise.
- Live gate: new check C3b ("the invoice line is billed on the work order's Sales Order"). **Run live on 6 Dec 2026** (run LIVEGATE-2953319d, completion group, owner approved): C1 to C7 and C3b pass on ERPNext 16.61 / 16.60, so the invoice link fields work. CLEAN failed once because ERPNext refuses to delete a Sales Order that a cancelled invoice was billed on; the gate now keeps such an order cancelled, like the invoice and stock entry. All records of that run are cancelled (docstatus 2); no reservation, quotation or visit is left active.
- Not done: closing the Sales Order after completion (needs the live gate to prove the right call) and linking the Quotation to the Sales Order.

## 9. Owner decisions on the technician flow (6 Dec 2026)

Recorded on the owner's "Yes, record and start". They answer the open questions of section 7.

1. **Second visit for procurement: yes.** One work order, several visits, one completion. Completion unlocks only when every procurement line is received.
2. **Receipt of a procured part:** the ERP Purchase Receipt is the source of truth. Ops may confirm by hand as an override. The technician never confirms receipt (separation of duties).
3. **Depot pick-up:** the technician confirms by tap, and voice is also accepted. One confirmation, no read-back. The server posts the Material Transfer depot to van and advances `dispatched_qty`.
4. **Lead time:** read from ERP, with a per-part default in FieldSure. Spoken as a range, never as a promise.
5. **Procurement cost and approval:** shown to the manager as information. A warning rule above an owner-set limit adds a manager approval. The limit value is still to be set by the owner.

UX rules for every slice: one next action per screen; every voice step has a tap fallback; only server-written wording is read back.

Build order: S1e, S1c, S1b, S1d, then S2 to S6 as in sections 4 and 7. S1e is started first because it needs no frozen file.

## 10. S1e built (6 Dec 2026, branch `claude/s1e-erp-refusal-e93c69`): ERP refuses the reservation

Closes gap G7 with no frozen file.

- **What counts.** A `FAILED` outbox row of kind `authorise` for the work order (the ERP rejected a reservation after FieldSure committed). `erp_deliveries.refused_authorisation` finds it.
- **Technician.** The receipt rows and Details no longer say "Your work is saved" for this case. They say the office could not reserve the part, the part is not held, and to tell the manager or office or say cancel (`copy.syncRefused`, en, hi-en, te-en, native scripts too). A failed completion keeps the old late wording.
- **Voice agent.** `office_hold` (server-written, `services/core/domain/office_hold.py`) is added to `get_job_context` and `get_operation_status` replies and to the resume opening, which no longer says "parts are reserved" in this case. The agent is told to say it word for word and not to complete the job.
- **Completion is refused** with `ILLEGAL_STATE` while the authorisation delivery is failed, so no stock issue or invoice is queued behind a reservation the ERP never made.
- **Ops.** The existing delivery view (CR33) shows the error plus the next step (`erpDelivery.refusedNext`).
- **Recovery.** Ops fixes the cause in the ERP (add stock or the missing Sales Order line) and uses Retry. The same event id and lookup-before-create make it safe. If the part cannot be supplied, the technician cancels it by voice and the manager approves, as for any cancellation; no new commit path and no skip.
- **Known limit.** The ERP side of a cancellation needs the original authorisation to be synced, and a failed row blocks later rows. So the cancellation is saved in FieldSure at once, but reaches the ERP only after Ops makes the retry succeed. A permanent refusal therefore needs an Ops "abandon" action, which is a new route (`docs/api.md`, frozen) and is left for the owner to decide.

## 11. CR34 option B built (6 Dec 2026, branch `claude/cr34-option-b`)

Closes the known limit of S1e without a frozen file.

- A full cancellation of a FAILED authorisation is now delivered even though its predecessor is FAILED, but only when all of these hold: the failed row is the only unsynced row ahead of it, it is that authorisation's own cancellation, the cancellation removes every line, and the ERP holds no record of the authorisation (no reservation, quotation or visit found by event id).
- The cancellation ends `SYNCED` with `erp_ref = {"nothing_in_erp": true, ...}` and makes no ERP write. The failed authorisation stays `FAILED` and visible to Ops.
- Still blocked: a partial cancellation, an authorisation the ERP partly recorded (Ops fixes the cause and retries, or the cancel waits), and any case where the ERP cannot be reached to check.
- A Sales Order the work order already has in the ERP is left as it is (it holds no reservation).

## 12. S1c built (6 Dec 2026, branch `claude/s1c-depot-pickup-eb14fb`, CR35): depot pick-up

Closes gap G1. Frozen files changed through CR35: `docs/api.md` (one route), `services/worker/erp/base.py` (`transfer_to_van`), `services/core/domain/contracts.py` (`ConfirmPickup`, tool name `confirm_pickup`). No schema change.

- **How it works.** The technician taps Collected (or says it). The server collects every depot line of the job that is reserved and not collected, in one transaction: stock and the reservation line move to the technician's van, `dispatched_qty` advances, the job version goes up, and a `pickup` outbox row asks the ERP for the transfer. No read-back, no approval, no quantity from the model or the tap.
- **ERP.** Release the depot reservation, post a Material Transfer depot to van, reserve on the van against the same Sales Order line; each step has its own event id and looks up before it creates. Completion then issues from the van.
- **Decisions made in the build.** Completion of a depot part that was never collected is refused (plain reason) rather than issued from the depot. A collected part cannot be cancelled. Whole line only, no partial pick-up. Return to depot is not built.
- **Screens.** Collected is the one primary action on the saved screen while a depot part waits; the server-written sentence (`services/core/domain/pickup_note.py`) is shown there and said by the agent on resume and in `get_job_context`.
- **Open.** Live gate group `pickup` has not been run against a real ERP. A technician without a van profile cannot collect. Owner decision still open: should the office be able to collect on the technician's behalf (a Ops route)? Not built.


## 13. S2 built (6 Dec 2026, branch `claude/s2-job-detail-532ef4`, CR36)

Gap F1 is closed for the fields the owner approved: symptom (required on create), site name and address, contact name and phone, a visit window, and an SLA due time computed from priority and creation time (urgent 4 h, high 8 h, normal 24 h, low 72 h). They are plain text for people: no rule, price or draft hash reads them, so editing them voids nothing. Ops posts and edits them; the technician card and job screen show them with a tap-to-call link; the manager approval card shows symptom and site; the agent reads symptom and site; the service report prints symptom, site and window (not the contact). Section 4 slice S2 is done except "priority" and "notes", which already existed. Remaining for later slices: a customer record that owns the site and contact (today they are typed per job), and a customer message when the technician is on the way.

## 14. S6 built (6 Dec 2026, branch `claude/s6-job-timeline-6d4282`, CR38): job timeline

Closes gap F9 with one read route and no schema change.

**What already existed (reviewed first).** `GET /v1/jobs/{id}/actions` (agent steps: heard, tool calls, server decisions, human steps, commit, ERP), the receipt and ERP state (`status.py`), the Ops ERP delivery view (CR33), approvals with notes (CR29), and the Ops job detail. These are separate views, each from one source. The action rows are agent-centred wording, not a business history, and carry no ERP document names, no failure reason for Ops, and nothing customer-safe.

**What was missing.** One ordered list across sources; job created and detail edits; the manager's decision with who and when; read-back and confirmation times; the receipt id; ERP document names; failed and retried deliveries; the invoice reference; depot pick-up; a customer-safe subset.

**Built.** `services/core/domain/timeline.py` (entry kinds, ordering, role and customer filters, entry builder; no database), `services/core/db/repo/timeline.py` (read only), `services/core/workflows/timeline.py`, route in `routes/jobs.py`. Web: `JobTimeline` in the Ops job panel, the manager request detail (folded log) and the technician Details sheet, copy in en, hi-en, te-en and native scripts.

**Known limits.**
1. Assignment and claim time are not stored anywhere, so there is no "assigned" or "claimed" entry. A small audit row written by claim and assign would fix it (write path, left for the owner).
2. A failed ERP delivery is shown at the time it was queued; the failure time is not stored. Retries show at their own time.
3. Scheduled shows at the start of the visit window, which can be in the future.
4. Draft edits (versions) are not listed one by one, and a draft has no stored author, so "prepared" is attributed to the assigned technician.
5. The completion and credit-note ERP names are shown only as the worker stores them in `erp_ref`.
6. The service report does not carry the milestones yet: left for S4 (it would reuse `customer_safe`).
7. No public customer link: the customer view exists as `audience=customer` for signed-in roles only. A link needs its own access rule.

**Owner decisions.** Add an audit row on claim and assign (to get assignment times)? Should a technician see the manager's name on the timeline (today yes, as in the draft view)? Customer link: token, expiry and what it shows.
## 15. S1b built (6 Dec 2026, branch `claude/s1b-procurement-0b5974`, CR37): procurement parts

Closes gaps G2, G3, G4 and G8. Frozen files changed through CR37: `events.py` (`procurement.updated`), `contracts.py` (`RuleId.R12`), `base.py` (`request_part`, `part_request_status`, `cancel_part_request`), `docs/api.md` (one route), and migration `0012_procurement.py` (another session may add a revision at the same time: renumber at merge).

- **State.** A procurement reservation line carries `fulfilment` (`requested`, `ordered`, `received`, enum `Fulfilment`), the lead time range, the cost to the company and who received it and how (`erp` or `ops`). States only move forward. "Waiting for part" is derived (authorised job with a part not received), not a work order status.
- **ERP.** Saving the order writes a `procurement` outbox row behind the authorisation. The worker raises one purchase-type Material Request per line, event id `<operation>:procurement:<line>`, lookup before create. Every 60 seconds the worker asks the ERP about each open request: a Purchase Order makes it `ordered`, a covering Purchase Receipt makes it `received`. The item's lead time in the ERP replaces the default and is spoken as `d to d+1` days.
- **Receipt.** The ERP Purchase Receipt is the truth. Ops can tap Mark received on the job (route fenced on the job version, audit row, event). The technician has no route and the agent has no tool.
- **Completion** is refused (`propose_completion` and the commit) while a part with quantity left is not received. This is the second visit of owner decision 1: authorise on visit one, complete on visit two.
- **Cancel.** A `requested` part can be cancelled by voice and the worker cancels the Material Request. Once `ordered` or `received` the voice cancel is refused with "ask the office": a part on a purchase order or already here is never dropped. Procurement holds no FieldSure stock, so cancelling moves none.
- **Cost.** `R12` sums quantity times the part's purchase cost (else its customer price, an over-estimate) over the procurement lines of a draft. At or below `PROCUREMENT_COST_LIMIT_PAISE` it is information on the manager card; above it adds a manager approval. **The limit is not set by the owner. The default is Rs 5,000 (500000 paise), provisional.**
- **Wording.** The read-back says "ordered, about 2 to 3 days" for a procurement line; the saved screen, job cards, voice resume and `get_job_context` say the waiting sentence (server written, three languages). Ops sees the request, its state and Mark received; the manager sees the cost as information.
- **Not built.** Posting the Purchase Receipt stock into FieldSure inventory or issuing it in the ERP at completion (the ERP issue still skips procurement lines; the invoice bills them). A notification to the technician and manager when the part arrives beyond the screen refresh. Partial cancellation of a procurement line (the request stays whole, so the delivery records it as unsupported). Live gate group `procurement` is written but has not been run: Material Request needs the `fieldsure_event_id` custom field on the site first.



## 16. S1d built (6 Dec 2026, branch `claude/s1d-split-sources-5f60d9`, CR39): split sources

Closes gap G5. Frozen files: only a comment in `contracts.py`; no schema change. Full list in `docs/change-requests.md` section 39.

- **How it works.** The technician says how many; the model passes the whole quantity. The server fills the van first, then depots, then procurement, and saves each portion as its own line with its own source. Approval hash, caps, stock checks, reservations, depot pick-up and procurement states then work per portion unchanged.
- **Never silent.** The patch reply carries `source_note`, the read-back says per source how many come from where and what waits, and the audit row records the choice.
- **Decisions made in the build.** Other vans are never used when the technician's van is known. A voice cancel of a split part takes the order first, then the depot, then the van; an ordered portion refuses the whole cancel. A part used from several places must be reported per source at completion.
- **Open.** Live ERP behaviour of a collected depot portion next to a van portion of the same part (see CR39). S3 labour lines follow after merge.
## 18. S5 built (6 Dec 2026, branch `claude/s5-invoice-mode-c0469e`, CR41): invoice mode, GST, payment status

Closes flaws F6, F7 and F10 as far as the owner's provisional defaults go (finance-reviewed invoices, 18 percent GST as its own line, optional client GSTIN). Frozen files changed through CR41: `base.py` (`create_invoice` terms, `submit_invoice`, `invoice_status`), `docs/api.md` (three Ops routes and an `invoice` object on the receipt and on a completed job), and migration `0013_invoice_mode.py` (another session may add a revision at the same time: renumber at merge). `contracts.py`, `events.py` and the voice tools are untouched.

- **Mode.** `INVOICE_MODE` is `finance_review` (default) or `auto`. The completion commit writes the invoice terms into the outbox row, so a later setting change never rewrites a queued invoice. In `finance_review` the worker creates the Sales Invoice with docstatus 0 and records an `invoices` row in the same transaction; in `auto` it is submitted and the row says `invoiced`. Lookup before create and `fieldsure_event_id` are unchanged.
- **Review.** Ops sees "Invoices to review" on the Jobs tab and submits. The submit is an outbox row `<completion operation>:invoice_submit` behind the completion row; the worker submits the draft, a retry is safe. No new role: `ops` reviews, a manager gets 403, a technician has no route, and `ops` still never approves a repair. A credit note is refused while the invoice is still a draft.
- **GST.** One tax line, integer paise, round half up: `(subtotal * rate_bp + 5000) // 10000`, 1800 bp by default, at most 2800. It is an ERP tax row of type Actual so the ERP total is the server's number. The client may have a GSTIN (format only, no lookup) and a place of supply (free text). No e-invoicing, no IRN. Credit notes carry no tax yet.
- **Payment status.** The worker reads the Sales Invoice status every 60 seconds (draft, unpaid and partly paid mean invoiced, paid, overdue). The receipt and the jobs list show `not_invoiced`, `draft_pending_review`, `invoiced`, `paid` or `overdue` as a read-only object. Cancelled invoices and returns leave the state alone.
- **Screens.** Ops: review panel with submit and client tax details, state on the job. Technician: state in the job details sheet. Copy in English, Hinglish and Telugu-English (native script for the state words).
- **Not built.** The service report (`reports.py` belongs to S4, so the invoice state is on the receipt and the jobs list but not yet on the report); tax on credit notes; item-level or mixed GST rates; GST inclusive prices; a customer-facing tax invoice document; a notification when an invoice is paid; editing the GSTIN of an invoice already made.
- **Owner decisions.** (1) GST treatment: 18 percent exclusive on all billable lines is provisional. (2) Finance reviewer: `ops` for now; a separate finance role means a new `Role`, auth, routes and screens. (3) Whether `auto` is ever allowed in production.
- **Not verified.** Everything against a real ERPNext: the draft invoice, the Actual tax row, the India Compliance fields, submit by PUT and the status words. The live gate group `invoice-review` is written (opt-in, dry run by default) and was not run.

## 17. S4 built (6 Dec 2026, branch `claude/s4-service-report-c09c9c`, CR40): service report

Closes gap F8 and the customer-document part of F3. Owner approved the slice on 6 Dec 2026 ("Yes, start all three"). Storage and retention are provisional owner defaults, listed under the decisions below.

**What exists.** A per-job report with work notes, up to 3 before and 3 after photos, and the customer's sign-off (name, a drawn or typed signature kept as data, and the time). Staff read it on the existing `GET /v1/reports/{wo}` (JSON and PDF, both now carry notes and sign-off). There is a print view in the web app (`/report/{wo}`, uses the browser's print or save as PDF) and a customer link (`/r/{token}`, no login, read only).

**Who does what.** Only the assigned technician writes notes and photos and records the sign-off, from the Details sheet of the job. Ops reads the report, makes and withdraws customer links. The manager reads the report (a link on the approval card). The sign-off is stored as data and changes nothing else: not the work order status or version, not a draft, not an approval. After the customer has signed, notes and photos are refused, so the signed report cannot change under the customer.

**Customer link.** Ops makes it with a duration (1 to 720 hours, default 72). The token has 256 random bits and is shown once; the database keeps only its SHA-256. An unknown token answers 404, an expired or withdrawn one 410, and the answer is never cached. What the customer sees is built field by field by `domain/service_report.customer_view`: client, asset, symptom, site, visit window, work notes, parts used with covered or charged and the net charge, sign-off, photos, and the customer-safe milestones of S6 (created, scheduled, authorised, completed, invoice, with fixed wording). Never a phone or contact, a staff name, an approval note, a cap, a credit note reason, a part or warehouse id, or an ERP error. A new field on the internal report stays hidden until it is added to that function on purpose (tested).

**Photos.** Stored in a private bucket behind `platform/photos.py` (the Google adapter is in `platform/gcp/photos.py`, an in-memory fake is used in tests). The type is decided from the first bytes (JPEG, PNG, WebP), at most 5 MB, at most 3 per kind. Reads are only by signed links of 10 minutes, made each time the report is read. The bucket is defined in `infra/gcp/setup-photos.sh` and has not been created. If `REPORT_PHOTO_BUCKET` is not set, photo upload answers that storage is not set up and everything else still works.

**Retention.** `REPORT_PHOTO_RETENTION_MONTHS` (default 12). Each photo row has `retain_until`; nothing deletes automatically. The purge path is `workflows.service_report.purge_expired` (deletes the object, then marks the row, writes an audit row); see the runbook section "Service report".

**Not built.** Labour lines and the rate card (S3), customer name and phone of record (S2 left the contact per job), sending the link by email or WhatsApp, a customer-facing language setting on the job (the link reads `?lang=hi-en` or `te-en`), a scheduled purge, deleting a single photo, a time on site (start and end), PDF photos (the PDF lists the photo count only), a drawn-signature image in the PDF. Native-script copy exists for the technician editor only (draft, native review needed); the customer page and Ops words are Roman.

**Owner decisions still open.**
1. Bucket: private, project region, signed links, 12 months, no automatic deletion are provisional defaults. Confirm, or set another retention.
2. Do the work notes go to the customer as written (today yes, with a hint on the screen), or does the technician write a separate customer note?
3. May the technician make the customer link at the visit (today Ops only)?
4. Should the customer see the net charge on the report (today yes), or only the invoice?
5. A hard backstop lifecycle in the bucket (an optional variable in the script, off by default).

## 19. S3 built (6 Dec 2026, branch `s3-labour-lines`, CR42): labour and service lines

Closes flaw F2 (change request 42, migration `0015_labour_lines.py`).

**Model and pricing.** `DraftLine.line_kind` (`"part"` or `"labour"`) distinguishes spare parts from labour/service lines (`hr` or `visit`). The model proposes a service id and integer quantity via `apply_draft_patch` (`line_kind="labour"`); it never states a price. The server resolves the rate from `rate_card_rates` (client+tier, client, tier) falling back to `rate_cards.default_rate_paise`, rounds once per line half-up to whole paise (`round_half_up_paise`), and reuses `contract_coverage` so covered labour charges zero to the customer while keeping `cost_paise` on the rate card for reporting. Travel time is non-billable for now.

**Rules, read-back, ERP and UI.** Patching, validation (`R02`-`R05`, `R08`, `R09`), approval hash, version bump and server read-back (`en`, `hi-en`, `te-en`) cover labour lines identically to parts while skipping warehouse/stock/repeat-repair checks. On commit, labour lines create `operation_lines` (`line_kind='labour'`) with no inventory reservation or stock issue, and bill as service items on the ERP Sales Invoice through the outbox (`fieldsure_event_id`) with S5 GST. `erp/live_gate.py` adds an opt-in `--only labour-invoice` check (dry run by default). `GET /v1/jobs/rate-cards` exposes active rate cards (`JobContext.rate_cards`), `POST /v1/admin/rate-cards/{service_id}` lets Ops edit default rates, and `DetailsSheet` / `units.ts` display labour quantities and rate cards.
