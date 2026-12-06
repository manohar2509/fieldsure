
## 8. S1 built (6 Dec 2026, branch `claude/erp-s1-links`)

- The Sales Invoice line now carries `sales_order` and `so_detail` for the work order's Sales Order line, when that line exists and covers the whole quantity. A line above the order quantity is billed unlinked, because ERPNext refuses to bill more than the order and a refused invoice would block the work order.
- Completion now also creates a Maintenance Visit marked "Fully Completed" (event id `<event>:visit`), next to the visit made at authorise.
- Live gate: new check C3b ("the invoice line is billed on the work order's Sales Order"). **Run live on 6 Dec 2026** (run LIVEGATE-2953319d, completion group, owner approved): C1 to C7 and C3b pass on ERPNext 16.61 / 16.60, so the invoice link fields work. CLEAN failed once because ERPNext refuses to delete a Sales Order that a cancelled invoice was billed on; the gate now keeps such an order cancelled, like the invoice and stock entry. All records of that run are cancelled (docstatus 2); no reservation, quotation or visit is left active.
- Not done: closing the Sales Order after completion (needs the live gate to prove the right call) and linking the Quotation to the Sales Order.
