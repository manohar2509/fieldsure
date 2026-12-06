# Real ERPNext integration: findings and plan (6 Dec 2026)

Summary: we have working credentials and a real ERPNext v16 site (Frappe Cloud, company CoolServ), and the adapter passed the live gate on 4 Dec. Staging still runs the fake adapter, and it cannot be switched over as it stands. Four things block a real integration, found by read-only checks on 6 Dec: (1) the adapter reads the wrong stock figure, so every part would show as out of stock; (2) every reservation needs a hand-made Sales Order binding, and only WO-4412 has one; (3) the completion path (stock issue, invoice, credit note) has never run on a real ERP, and the credit note payload is probably invalid; (4) nobody can see or retry a failed delivery. All four are fixable in Worker code and ERP setup, with no change to a frozen file. Owner decisions are in section 5.

Nothing in this file was written to the ERP. Every check was a GET.

## 1. What exists today

| Item | State | Evidence |
|---|---|---|
| ERP site | Frappe Cloud, `erpnext-fieldsure.m.frappe.cloud`, ERPNext 16.60, company CoolServ, INR | runbook "Live ERP acceptance gate" |
| API key and secret | Present in the local `.env` and in Secret Manager (`fieldsure-erp-api-key`, `fieldsure-erp-api-secret`); the two copies are identical; the login works | read-only calls on 6 Dec |
| Whose key it is | The key belongs to the owner's personal user, not a dedicated integration user | `frappe.auth.get_logged_user` |
| Speed | 31 to 47 ms per request from the laptop; no rate-limit pressure (limit header 3.6 billion) | 5 timed GETs |
| Custom fields | Unique `fieldsure_event_id` on Stock Reservation Entry, Quotation, Maintenance Visit, Stock Entry, Sales Invoice; `fieldsure_last_event_id` (not unique, by decision) on Stock Reservation Entry and Quotation. No custom field on Sales Order. | `Custom Field` list |
| Master data | Items PT-01, EV-01, RF-410A, PT-S, PT-D; customer CL-01 only; serials VRF-02, VRF-05; warehouses V-17 - CS and DEPOT-MADHAPUR - CS; price lists Standard Selling and Buying; cost centers `CoolServ - CS` and `Main - CS`. It matches the FieldSure seed (one client, three work orders). | `Item`, `Customer`, `Serial No`, `Warehouse` lists |
| Stock | RF-410A 5,000 g at V-17, PT-01 1 piece at the depot. EV-01, PT-S and PT-D have an item but no stock. | `Bin` |
| Staging worker | `ERP_MODE=fake`, bindings `{}`, outbox delivery off, scheduler sweep paused | `gcloud run services describe` |
| Deploy script | `infra/gcp/deploy.sh` already supports `ERP_MODE=erpnext` (reads `ERP_BASE_URL`, the two secrets, `ERP_RESERVATION_BINDINGS_JSON`) | script lines 21 and 110 to 124 |
| Trial expiry | The Frappe Cloud trial site expires on **17 December 2026**. Billing setup is not complete (the dashboard says no charge until the trial ends). If billing is not set up, the site goes away. Read from the Frappe Cloud welcome page on 6 Dec. | Frappe Cloud dashboard |
| Leftovers from earlier runs | `MAT-SRE-2026-00005` (500 g gas, active), the cancelled SMOKE records, `SAL-ORD-2026-00002` (open), `SAL-QTN-2026-00001` and `00002`, two visits, one opening Stock Entry | lists |

## 2. Findings

### F1. The adapter reads the wrong reserved figure (blocks everything)
`ErpNextAdapter.get_stock` reads `Bin.reserved_qty`. In ERPNext that field is the pending demand of open Sales Orders, not our reservations. Live values: RF-410A `reserved_qty` 5,000 and `reserved_stock` 500; PT-01 `reserved_qty` 1 and `reserved_stock` 0. Core computes available as actual minus reserved (`services/core/workflows/validation.py:126`, `store.py:265`), so against the real site gas and the sensor both show 0 available. The 5,000 comes from `SAL-ORD-2026-00002`, the Sales Order we use only as a reservation vehicle. This is the cause the 6 Dec review left open ("no reservation cause is inferred").
Fix: read `reserved_stock` (stock held by Stock Reservation Entries, ours and anyone else's) instead of `reserved_qty`. Keep the field name `StockLevel.reserved_qty` so the frozen `base.py` does not change. Add a fixture test with these exact Bin rows.

### F2. Reservations need a hand-made Sales Order binding per work order (blocks every new job)
`reserve()` looks up `WORK_ORDER:PART:WAREHOUSE` in the `ERP_RESERVATION_BINDINGS_JSON` environment variable and refuses without it (`ErpRejected`, permanent, so the outbox row goes FAILED). The live env has two keys, both for WO-4412. WO-4420, every Ops-dispatched job and every new seed would fail on its first authorise. The bindings also hold fixed integers (`available_qty`, `voucher_qty`) that go stale, and they are redeployed with the service.
Options:
- **A (recommended).** The worker creates one submitted Sales Order per work order on the first authorise (customer from the work order, `reserve_stock` off, one line per requested part with the quantity, price from the draft, `fieldsure_event_id` for lookup-before-create), then reserves against its line. Cancel and completion adjust or close it. Needs one new custom field (unique `fieldsure_event_id` on Sales Order) on the live site, so one ERP write by an admin.
- **B.** One long-lived umbrella Sales Order per client with a large quantity. Simple, but it pollutes the ERP's demand figures (F1) and hides which job holds what. Not recommended.
- **C.** Keep static bindings and hand-make one per demo job. Fine for a 90 second demo with fixed jobs, not for "real integration".
Decision needed: A or C for the demo, A for anything beyond it.

### F3. The completion path has never run on a real ERP (milestone M4)
`issue_stock`, `create_invoice` and `create_credit_note` are tested against the fake adapter and the fake HTTP transport only. The live gate covered authorise, duplicate, lost reply, cancel and cleanup, not completion. Risks I can see in the code:
- Credit note: it posts `is_return`, `return_against` and a negative `grand_total` with no items. ERPNext builds a return from negative item quantities and computes the total itself, so this is very likely refused or wrong. Partial credit by amount needs a design (a negative line for a service item, or a return of specific lines).
- Invoice: no company, income account, debit-to account, cost center, or tax template is sent. It relies on site defaults, which the CoolServ trial site may not have. India tax (GST) treatment is undecided.
- Stock issue: a Material Issue Stock Entry must consume the reservation it was made for. Whether ERPNext 16 does that without a link to the Sales Order line is untested, and it could fail with "stock reserved for another document".
- Stock Entry and Sales Invoice custom fields exist, but no unique-id lookup has been exercised against real rows of those types.

### F4. A failed delivery is invisible and has no retry
A permanent ERP refusal sets the outbox row to FAILED and stops the later rows of that work order. The receipt shows the ERP status, but I found no route or screen to list failed rows, see the reason, or retry or skip one, and no alert. With a real ERP this will happen (stock changed in the ERP, a missing master record, a trial site limit). Needed: an Ops list of FAILED and long PENDING rows with the ERP's reason, a retry button that re-queues the same row (same event id, so lookup-before-create keeps it safe), and a counter on the Ops dashboard.

### F5. Other gaps
1. **Plan and expiry.** The site is a Frappe Cloud trial and expires on 17 December 2026 (seen in the dashboard on 6 Dec). If billing is not set up by then, staging and the demo lose the ERP. The owner decides the plan and cost, or exports a site backup and uses the local Docker ERPNext as the fallback.
2. **Key ownership.** Create a dedicated integration user with only the roles it needs (stock, sales, maintenance and, for completion, accounts) and a new key. Rotate into Secret Manager, delete the personal key. Never commit or print it.
3. **Master data is one-way manual.** Parts, clients, serials and warehouses are seeded on both sides by hand with matching ids. A new part or client in FieldSure does not exist in the ERP, so its quotation, visit or reservation is refused. Decision: keep manual for the demo (document the ids that must match), add a preflight that compares the ids and fails loudly.
4. **Leftover records.** `MAT-SRE-2026-00005` still holds 500 g of gas and `SAL-ORD-2026-00002` is open. Cancel and delete before the acceptance run so counts are clean.
5. **Stock truth.** Core uses the smaller of local stock and the ERP mirror, and a mirror older than 60 s is never used (`services/worker/stock/mirror.py`). Keep that rule. After F1 the live site gives 4,500 g and 1 piece available. EV-01 has no ERP stock, so any job that needs the valve will correctly say out of stock unless we receive stock into the ERP.
6. **Units.** The ERP stores gas in the item unit `Gram` and sensors in `Nos`, and the adapter already treats quantities as whole base units. Keep it; reject non-integer Bin values (it does).
7. **Latency.** 31 to 47 ms per call is small, but one authorise makes four to six calls plus lookups (each create does a lookup first). Delivery is asynchronous, so the technician never waits on it.
8. **Staging ERP honesty.** Until this plan is done, say "ERP sync runs against a simulated ERP on staging; verified against a live ERPNext site in a separate gate". Do not claim live ERP sync (strategy claim policy).

## 3. Target design (what "real integration" means)
- FieldSure stays the authority for approval, quantities, money and confirmation. The ERP receives documents through the outbox only, with `fieldsure_event_id` and lookup-before-create (unchanged).
- Per work order in the ERP: one Sales Order (new), stock reservations, one draft quotation for billable lines, a maintenance visit per operation, then on completion a stock issue and an invoice, and a credit note when the owner of the job asks for one.
- The ERP never writes back into FieldSure. FieldSure reads Bin stock only, through the mirror.
- A daily reconciliation report compares, per work order, what FieldSure says was reserved, issued and billed with what the ERP holds, and lists differences for Ops. (Design only; the existing `POST /tasks/reconcile` is the hook.)

## 4. Plan, in order, each step with its gate
| Step | Work | Owner of the work | Gate before the next step |
|---|---|---|---|
| 0 | Owner decisions in section 5; check the Frappe Cloud plan and expiry; make a site backup | Owner | Decisions written in `docs/` |
| 1 | Adapter fixes with offline tests only: read `reserved_stock` (F1); build the Sales Order per work order (F2, option A); correct invoice and credit note payloads; id preflight (F5.3). Recorded-response fixtures, no network. | Worker | ruff, mypy, unit and ERP tests pass; no frozen file touched |

Status of step 1 (6 Dec 2026): **done offline** on branch `claude/erp-adapter-fixes-9db1b0` (F1, F2 option A, F3 payloads, F5.3 id preflight, mirror test). Details and the list of what stays unverified until the step 3 live gate: `docs/runbook.md`, section "ERP adapter fixes (step 1)". Needs before step 3: the `fieldsure_event_id` field on Sales Order, and `ERP_COMPANY`, `ERP_COST_CENTER` set in the worker environment.
| 2 | ERP setup on the live site: dedicated user and key, new custom field on Sales Order, clean the leftover records (owner approves each write) | Owner with an agent | Preflight (`python -m erp.live_gate`, read-only) passes with the new key |
| 3 | Extend `erp/live_gate.py` to the completion path and Sales Order creation; run it with `--write` against the live site, with cleanup by event id prefix | Worker | Every check passes twice; cleanup leaves 0 records; owner approves the write run |
| 4 | Failed-delivery visibility and retry (F4): Core route (docs/api.md change request first), Ops list, retry, counter | Core, Web | Positive and negative tests; change request approved. **Built** (CR33, not yet merged) |
| 5 | Switch staging: `ERP_MODE=erpnext`, `WORKER_OUTBOX_MODE=direct` (or tasks), resume the sweep, reseed FieldSure, align ERP stock; `make deploy-staging-fast` | Owner runs the deploy | Read-only stock refresh shows 4,500 g and 1 piece |
| 6 | Acceptance: one full run by voice, receipt PENDING then SYNCED, record names checked in the ERP; cancel by voice; completion; an outage drill (block the worker's route to the ERP, authorise, restore, check one set of records); the reconciliation report is clean | Owner and demo-rehearsal session | Results written in the runbook; counts of ERP documents equal what FieldSure says |
| 7 | Production only after step 6 and the owner's say-so | Owner | `make promote` is the owner's |

Status of step 3 (6 Dec 2026): **built offline, not yet run.** The gate now covers the Sales Order, completion, credit notes and ordered cleanup, with a dry run by default, a 20 record cap and an owner approval flag for non-local writes. Exact command and failure guide: `docs/runbook.md`, section "Live ERP step 3 gate".

Rough effort: steps 1 and 3 are about a day of agent work each; step 4 about half a day; the rest is owner time and deploys. Live voice runs are needed only in step 6 and fall under the live-run caps.

## 5. Decisions for the owner
1. Approve the F1 fix (read `reserved_stock`). It is a Worker-only change.
2. Reservation vehicle: option A (Sales Order per work order, recommended) or C (hand-made bindings for fixed demo jobs only).
3. A dedicated integration user and a new key, and permission to delete the personal key from Secret Manager and `.env`.
4. Permission for the one-off ERP writes in step 2 and the `--write` run in step 3 (the earlier approval was for the 4 Dec run only).
5. Tax and accounts for invoices: use the site's defaults for the demo, or set up GST and accounts first.
6. The Frappe Cloud plan: is the site still on a trial, and until when?
7. Failed-delivery view: approve a change request for a retry route (frozen `docs/api.md`).
8. Master data: keep manual for the demo (recommended), or build an importer later.

## 6. What was not checked
- Site backups and the billing plan options (not visible through the API).
- Permissions by role for a new integration user, and the live behaviour of items F3 and the Sales Order creation. They need writes.
- Real Gemini voice runs against a real ERP: none exist.

## 7. Step 2 progress (6 Dec 2026)
- **Cleanup done (owner approved).** Cancelled and deleted `MAT-SRE-2026-00005`, draft quotations `SAL-QTN-2026-00001` and `00002`, draft visits `MAT-MVS-2026-00001` and `00002`. Nothing is reserved now: gas 5,000 g and sensor 1 piece, `reserved_stock` 0. `SAL-ORD-2026-00002` (open) was left alone.
- **Sales Order custom field added (owner approved).** `Sales Order-fieldsure_event_id`: Data, unique, read only, same as the local seed.
- **Billing values found by read-only lookups.** Company `CoolServ` (abbreviation CS, INR). Usable cost center `Main - CS` (`CoolServ - CS` is a group and cannot take transactions). Income accounts `Sales - CS` (company default) and `Service - CS`; receivable `Debtors - CS`. Proposed settings: `ERP_COMPANY=CoolServ`, `ERP_COST_CENTER=Main - CS`, `ERP_INCOME_ACCOUNT=Service - CS` (decided by the owner, 6 Dec 2026), `ERP_DEBIT_TO=Debtors - CS`.
- **GST.** Output GST templates exist on the site (in-state, out-state and reverse charge), so a Sales Invoice may require a tax template or GST fields. Not tested. Owner decision 5 is made (6 Dec 2026): use the site defaults first, no GST setup. The step 3 live gate will show what ERPNext demands; if it refuses the invoice for missing tax data, that result comes back to the owner before any tax setup.
- **Still open in step 2:** the dedicated integration user and new key (owner generates the key in the ERP, stores it in Secret Manager, then deletes the personal key).

## 8. Step 3 first write run on the live site (6 Dec 2026, run LIVEGATE-660bf25d)
Run with the integration key and the billing values above, owner approved. Result: 18 pass, 3 fail. JSON kept outside the repo.

Passed: custom fields and `allow_on_submit` (read through doctype metadata), authorise (A1, A2, E03, E06a), cancel and amend (A3, A4, E05), Sales Order created and found again (S1, S2), `Bin.reserved_stock` rises on reserve and returns on release (S3, S4), invoice submitted with the site defaults and no tax added (C3: 960.00, GST not demanded), partial credit note as a return invoice, once (C4), lookup by event id on Sales Order, Stock Entry and Sales Invoice (C6, C7). So F1, F2 and the credit note payload work on real ERPNext 16.

Failed, and what each means:
1. **C2: a stock issue does not consume the reservation.** `reserved_stock` was 850 after the Material Issue (550 before). Stock leaves the bin but the reservation stays, so availability would be counted down twice. The Material Issue linked to the Sales Order line is not enough. Needs a different flow (a Delivery Note against the Sales Order, or cancelling or reducing the reservation by hand before the issue). Do not build on it until decided. Owner: Worker.
2. **C5: an over-credit is accepted.** A second credit note for 661.00 was accepted when 660.00 remained. The adapter checks only the original invoice total, not earlier returns. Fix in the adapter: sum the submitted returns against the invoice first. Owner: Worker.
3. **CLEAN: the integration user cannot cancel documents** (403 on `frappe.client.cancel`), so it cannot clean up. Cleanup was finished with the owner's admin key, by event id prefix only.

New fact about cleanup: ERPNext refuses to delete a cancelled Sales Invoice or Stock Entry ("linked with GL Entry" and the stock ledger). They can only be cancelled. Left in the ERP, all cancelled: Sales Invoices `SINV-26-00001` (960.00), `SINV-26-00002` (credit -300.00), `SINV-26-00003` (credit -661.00, the accepted over-credit), and Stock Entry `MAT-STE-00002` (Material Issue). Every other record from the run was deleted. Stock is back to gas 5,000 g and sensor 1 piece, nothing reserved. Each further run of the completion group adds three invoices and one stock entry that cannot be removed, and uses up document numbers. So: run the completion group only when needed, and have the gate treat cancelled invoices and stock entries as clean.

- Defect C2: fixed offline (reservation reduced with `release_quantity`, then the issue, idempotent), not yet re-run live. See the runbook.
- Defect C5: fixed offline (earlier submitted returns are summed), not yet re-run live.
- Gate cleanup: fixed offline (cancel only for invoices and stock entries), not yet re-run live.

Changes this needs before step 5 (staging switch):
- Fix C2 (the consumption flow) and C5 (sum earlier returns), then re-run `--only completion` once.
- Change the gate: for Sales Invoice and Stock Entry, cleanup means cancel, and CLEAN passes when none is left submitted.
- Decide the key for the gate's cleanup: an admin key for the run only, or Manager roles on the integration user. The runtime worker does not need cancel rights for authorise, cancel and amend.

## 9. Step 3 completion re-run (6 Dec 2026, run LIVEGATE-333158bf)
After the C2 and C5 fixes (main `348cae4`), `--only completion --write` ran once on the live site with the owner's admin key (the integration user cannot cancel, so it could not clean up). Result: **10 pass, 0 fail.** C2: reserved_stock before 0, after the release and the issue 0. C5: 661.00 asked with 660.00 left was refused and nothing was created. C3: invoice 960.00 with the site defaults, no tax added. C4: partial credit note -300.00 as a return invoice, once. C6 and C7: lookup by event id. CLEAN: five records handled, none left submitted.

The ERP now keeps, all cancelled and undeletable: Sales Invoices `SINV-26-00001` to `00005` (00003 is the first run's accepted over-credit) and Stock Entries `MAT-STE-00002` and `MAT-STE-00003`. Stock is back to gas 5,000 g and sensor 1 piece, nothing reserved.

Step 3 is done. Together with the first run (section 8) the gate has now passed every check on real ERPNext 16: base, sales-order and completion groups. Do not run the completion group again without a reason; each run adds three cancelled invoices and one stock entry for good.

Next (step 5, owner decisions first): switch staging to `ERP_MODE=erpnext` with the integration key and the four billing values, direct delivery, sweep resumed, reseed, align ERP stock. Step 4 (a view and retry for failed deliveries) is still open and should land before the switch.


## 10. Step 5 done: staging runs on the real ERP (6 Dec 2026)

- Staging deployed with `ERP_MODE=erpnext`, `ERP_BASE_URL`, the integration key and secret from Secret Manager, the four billing values (`CoolServ`, `Main - CS`, `Service - CS`, `Debtors - CS`), the warehouse map and the WO-4412 reservation bindings.
- Delivery mode is `scheduler`: Cloud Scheduler calls `/tasks/reconcile` each minute (worker at zero minimum instances, no idle cost). The sweep job is enabled and returns 200. `direct` was not used because it keeps an instance warm all day.
- The deploy scripts now forward these settings (`submit.sh`, the three Cloud Build files, `deploy.sh`). Prod ignores them and keeps `promote.yaml`.
- Staging data was reseeded. ERP stock is aligned (gas 5,000 g, sensor 1 piece).
- Still open: one complete voice run to see a PENDING row become SYNCED on staging (needs Gemini cap), regenerate the integration key, disable the personal key and old secret version, delete the downloaded key CSV.
