# v19.0.2.2.3 — PO and SO quantities in Project Costing

- SO Products Only (enabled automatically from Sales Order, otherwise off) filters preview rows to products on that SO. Accounting records are not modified.
- PO Ordered Qty and PO Received Qty come from the **exact purchase.order.line** referenced by the posted bill line, only when the product matches.
- Cost Source distinguishes PO-linked bill cost from other analytic expenses. PO quantity is zero for unlinked analytic lines, not estimated.
- SO Delivered Qty remains the Odoo sale.order.line.qty_delivered total and may repeat for multiple costing lines of the same product. PO quantities can also repeat across accounting rows. **Do not sum these columns over analytic rows.**
- Amount and Unit Cost remain accounting-based, not delivery-cost-based. Undelivered products can still have posted accounting expense; the filter does not zero accounting costs.
- Purchase Orders button displays only PO orders referenced by visible, matched accounting rows.
- Existing menu and all original accounting logic retained.
