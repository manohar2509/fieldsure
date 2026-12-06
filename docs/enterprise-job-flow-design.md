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
