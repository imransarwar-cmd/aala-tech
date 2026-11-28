# DVZ Stock Plus — Odoo 19 Community

A **separate extension**, technical name `dvz_stock_plus`, that depends on the existing `dvz_stock_reserve` (v1.15+) and standard `sale_stock`. It does not overwrite or modify any files of the existing addon.

## Delivered features

- Inventory Settings > DVZ Stock Plus: independent enable/disable toggles for SO project auto-link, live stock availability, overview, audit, Excel export, bulk review, and partial-release manager approval.
- Auto-project linking for standard SO delivery moves when and **only when** the SO has an explicit `project_id`, or a unique project has a `sale_order_id`/`sale_order_ids` reference. Empty project remains empty if no exact reference exists. Refresh past SO moves using Action > DVZ Review / Auto-link Project / Audit.
- Existing combined reservation register remains the authoritative source (both manual and standard SO outgoing stock moves). Adds optional SO, On Hand, Warehouse Reserved and Free Qty columns; search / group Sales Order.
- Overview accessible from Aala Stock Reservations; counts Manual vs Standard, demanded, reserved, delivered and shortage. **Warning:** quantity sums across unlike products/UoMs are not a meaningful physical total; use filtered/grouped product report.
- Export XLSX report with project, customer, product, manual/SO type and status filters; 10,000 line safety limit.
- Periodic allocation **snapshot audit** each 30 minutes in rotating 500-stock-move batches; on-demand sync through the stock move bulk action; logs observed quantity/status changes rather than inventing stock events.
- Optional two-person review before partial unreserve. A different Inventory Manager must approve, after which an Inventory Manager executes. The standard DVZ release wizard revalidates quantities and restrictions before modifying stock. Default OFF.
- No direct SQL writes, no stock.quant or stock.move.line edits added by this extension, no automatic physical delivery, and no destructive migration hooks.

## Installation

1. Keep the original `dvz_stock_reserve` installed and intact. Verify it works first.
2. Put `dvz_stock_plus` in your own Odoo 19 addons path beside (not inside) `dvz_stock_reserve`.
3. Update Apps List; install `DVZ Stock Plus` in a **cloned test database**.
4. Open Settings > DVZ Stock Plus to enable/disable options; save.
5. Open Aala Stock Reservations > Allocation Overview, All Reserved Stock, Allocation Audit History, Export Allocation, or Release Approvals.
6. Inventory Manager can select stock rows in All Reserved Stock and choose Action > DVZ Review / Auto-link Project / Audit.
7. Confirm safe behavior with one Manual reservation and one standard SO delivery. Check reserved qty, On Hand, release/return and approval sequences.

## Compatibility caveats

* Odoo 19 Community with the existing *exact* DVZ Stock Reserve v1.15 addon files. A full Odoo registry installation was not available for execution during creation; Python syntax and XML parsing were checked. If your local copy differs, test view inheritance and any custom SO/project mappings.
* This extension does not make partial release of picked or delivered stock available; physical returns remain a separate inventory action.
* The existing module's partial release directly edits `stock.move.line` through the Odoo ORM; this extension **does not change that legacy implementation**. Confirm inventory accounting/integrity in your test database before production.
* Global feature toggles apply across companies. No Odoo Enterprise-only modules required.
* Snapshot records are audit observations rather than a full historical transaction log; they may miss changes which occur and reverse between scheduled checks.
