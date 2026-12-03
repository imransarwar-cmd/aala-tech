# SO Delivered Qty change — v19.0.2.2.2

The Project Costing screen and Cost Details Excel now show `SO Delivered Qty` from `sale.order.line.qty_delivered` for the Sales Order used to open the report.

- Original analytic `quantity` is still preserved in the model and can be shown as optional `Analytic Qty` on screen.
- Original `amount`, `unit_cost`, `direct_cost`, and `total_cost` remain accounting-based and **do not** change with delivered quantity.
- If one product appears on multiple vendor bill/analytic rows, the SO delivered quantity will repeat on each row; do not sum this column across account lines.
- If no Sales Order is selected or no matching SO product line exists, SO Delivered Qty shows 0 (not a confirmed proof of no delivery for other sales orders).
- The existing `qty_delivered` comes from Odoo Sales: verify the product's delivery invoicing/tracking configuration and source records.
- This is a display correction, not yet an allocation of vendor bill amounts to delivered quantities. To report delivered cost, use linked validated stock moves/valuation, not vendor bill expense amount.

Install via **Upgrade** of the existing `dvz_project_delivery_cost` addon in the test database.
