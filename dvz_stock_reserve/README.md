# DVZ Stock Reserve — Odoo 19 Community

Technical name: `dvz_stock_reserve`. New models `dvz.reserve`, `dvz.reserve.line`.

Features: project/customer/warehouse reservation requests and stock move reporting.
The module has **no pre/post install hooks**, no raw stock SQL, and no stock.move.unlink().
Stock move creation, confirmation, assignment and cancellation use Odoo ORM.
It does not repair existing broken stock-reference relations. A fresh
install can still encounter a **pre-existing DB foreign-key issue** during
Odoo registry initialization. Repair that local test DB independently.

Dependencies: stock, project. Install in a disposable copy of the database
first. Stop any pending upgrade jobs before testing.

Caveat: creating demand moves to virtual Customer location does not deliver stock
until validated, but they remain stock moves; inspect warehouse operational
flows and tracked products before use in production.

Odoo 19 compatibility fix: stock.move has product_uom (not uom_id). Corrected list view and stock.move.create() values. Reservation line uom_id remains valid as it is a field on dvz.reserve.line.


Version 19.0.1.3.0: Remove invalid `stock.move.name` on reserve. Use Odoo 19 `description_picking`, retain `origin` as the reservation reference.


Version 19.0.1.4.0 report enhancements:
- Show Project (Many2one), Customer, Product, Demand, Reserved, Unreserved and UoM first.
- Toggle additional columns in the list-view column selector: transfers, locations, operation, dates, company, source document, etc.
- Filters for manual/standard, full/partial, project/customer populated or missing, outstanding demand, incoming-excluded internal source moves, outgoing/internal, date periods.
- Group by project, customer, product, locations, operation type, reservation type/state, reference, transfer, company, date/month.
- Register now excludes incoming receipts by requiring an internal source location; valid available assigned quantities only.
- Existing stock moves without a project association remain blank; this addon does not invent project mappings.
- Install by replacing the existing folder and upgrading dvz_stock_reserve, not installing a second module.
- Odoo registry validation and UI behavior still require a test database; local source is not accessible here.


Version 19.0.1.5.0
--------------------
- Added chatter audit trail to manual reservation records, reservation and release timestamps.
- Added product tracking type (None, Lot, Serial) and reserved lot/serial labels in the stock move register.
- Search reserved stock by lot/serial via the Lot / Serial search field, and filter/group by product tracking type.
- Added date filters for reservation history.
- No change to core reservation logic: confirming makes stock unavailable to other stock moves without removing it from physical On Hand.
- Release Reservation calls stock.move._action_cancel(), releasing assigned quants; it does not validate transfers or delete stock moves.
- Manual reservation uses a virtual customer destination for *uncompleted* stock moves; this may affect forecast demand, but not physical On Hand.
- Lot/serial numbers in the report reflect those assigned on stock move lines by Odoo. This version does not provide direct lot/serial selection on a manual reservation form.
- Requires the mail module for chatter. Upgrade on a local test database; test tracked and partially assigned products before production.


Version 19.0.1.6.0 — Controlled physical stock deduction
----------------------------------------------------------
- Confirm & Reserve: allocates quantities; physical On Hand stays unchanged.
- Prepare Delivery / Deduct Stock: available to Inventory Managers, only after FULL reservation, with a customer and assigned lots/serials for tracked products. Creates a normal outgoing stock.picking and associates existing reserved moves. It DOES NOT deduct yet.
- Open Delivery to Validate: opens the standard picking; click Odoo's Validate to physically deduct stock. This is irreversible by simple Unreserve. Use standard returns for delivered goods.
- Delivery Status shows pending/done, and list filters show deducted/pending.
- Multi-step warehouse routes are deliberately blocked from this shortcut; use standard workflows.
- No direct manipulation of stock.quant or stock.move.line, no stock.move.unlink.
- Upgrade on test database first. Not end-to-end tested in an Odoo 19 instance.


Version 19.0.1.7.0 — One-click release and traceable reference
--------------------------------------------------------------
- Release Reservation automatically cancels the associated *pending* delivery and any remaining open reservation moves, using Odoo's standard ORM cancellation.
- Already validated/done stock deliveries are NOT auto-returned; use the standard physical Return operation.
- Generates release reference ASR-REL/YYYY/#####; records release timestamp and chatter message with linked delivery.
- Optional Release Reason / Reference field can hold an approval/ticket number before release.
- Does not unlink stock moves or change on-hand quantities directly.
- Test on a local test database before production.


Version 1.8: Release button automatically reverses and validates a fully completed untracked delivery using the standard Odoo 19 stock return wizard, then records linked return picking and release reference. Confirmation dialog requires physical receipt. For tracked products, existing returns, partial/inconsistent deliveries, or custom return routes, the operation is blocked rather than inventing stock. Test on a local database.


Version 19.0.1.9.0 — Unified manual and standard stock report
- Rename report menu to All Reserved Stock; displays manual and standard Odoo reservations in the same list.
- Source column labels Manual vs Standard Odoo, search and Group By Reservation Type.
- Explicit Project Many2one remains visible. Historical standard moves may have no project; neither a customer name nor a picking reference establishes a reliable project.
- Inventory Managers can select standard Odoo stock moves in this list and use Action > Assign Project / Customer. Project required; customer change optional; reason required.
- Existing manual reservations remain linked to their project automatically.
- Audits mapping changes on associated picking chatter when one is present. Does not touch stock quantities, moves, or deliveries.
