
## 8. S1 built (6 Dec 2026, branch `claude/erp-s1-links`)

- The Sales Invoice line now carries `sales_order` and `so_detail` for the work order's Sales Order line, when that line exists and covers the whole quantity. A line above the order quantity is billed unlinked, because ERPNext refuses to bill more than the order and a refused invoice would block the work order.
- Completion now also creates a Maintenance Visit marked "Fully Completed" (event id `<event>:visit`), next to the visit made at authorise.
- Live gate: new check C3b ("the invoice line is billed on the work order's Sales Order"). **Not yet run live.** The link fields are untested against real ERPNext 16; run the completion group with owner approval before relying on them.
- Not done: closing the Sales Order after completion (needs the live gate to prove the right call) and linking the Quotation to the Sales Order.
