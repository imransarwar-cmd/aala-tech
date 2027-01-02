# DVZ Stock Workspace · Odoo 19 Community

## 19.0.1.4.1

Upgrade on staging and reopen Inventory → Reporting → Stock. Check the Non-zero On Hand filter with positive, negative and zero balances. Remove the filter to include zero balances. The cards follow the list filters. A personal default favorite may override action defaults. Avg. Cost displays two decimals on products and the report. Update Product Cost still calculates from source lines at configured Product Price precision.

## 19.0.1.4.0

Upgrade DVZ Stock Workspace on staging after replacing the module and restarting Odoo. Back up first. The stock grid shows Product Code, Descriptions and Avg. Cost. Personal column choices may override defaults. The original Odoo valuation unit cost is optional. Linked Project is hidden on both forms. Existing or uniquely matched project links still feed reservations.

Avg. Cost uses fully received confirmed PO lines accessible in the active company, across all dates and warehouses, per variant. Net received quantity must meet ordered quantity. Partially received and partially returned lines below that threshold are excluded. Net PO subtotals include discounts and exclude tax. Order currency rates and stock unit conversions are used. This excludes landed costs and invoice differences. This is a purchasing metric, separate from Odoo AVCO. Cost Basis on the product form explains zero values. Check individual variants for multi-variant products.

The report never writes product costs on opening or upgrade. In Inventory → Reporting → Stock, select products, review Avg. Cost, then click Update Product Cost and confirm. Use a manager with both Purchase and Inventory manager rights, product write access and full PO visibility. A restricted view of PO lines may give an incomplete average. Test one product first and check its valuation history. The update writes standard_price in the current company through the ORM. Odoo can revalue stock. FIFO, individually valued lots, non-stockable items, unchanged prices, zero and missing averages are skipped. Subsequent receipts can change Odoo Cost. No scheduled overwrite is installed.

## 19.0.1.3.0

Upgrade dvz_stock_workspace on staging before opening reservations. New stored links require a module upgrade. Back up first. Keep dvz_stock_reserve installed. This version expects its view_dvz_reservation_form XML ID. Existing access to Sales, Projects and Analytic Accounts is required for lookup. There are no new security groups.

Inventory → Reporting → Stock → Manual Reserve. Select a confirmed SO to fill Customer and the reference. The account comes from the SO header, a single project or a single unambiguous distribution. Type an exact Analytic Code and press Tab, or search by name or code in Project / Analytic Account. The short code input clears after lookup. A single linked project fills automatically. When several projects match, use a customer and confirm the account. No project is guessed. If none exists, the account remains on the reservation and the stock move has no project. The existing requirement for a customer or real project still applies. SO and customer must agree. A known order account must match. Clear the SO to return to manual entry.

Check switching between two orders, clearing the selection, exact and unknown codes, shared accounts and confirmation on staging. Selecting an SO never imports products, changes ordered quantities or posts a delivery. Existing free-text references are not converted.

## 19.0.1.2.3
All five stock overview count cards (Products, With reservations, Positive spare, Below buffer and Negative spare) now open the same full Inventory → Reporting → Stock product list view, with its inherited columns, buttons and existing optional-column preferences. Each card retains its original matching product IDs and warehouse/location/company scope; the drill-down stays read-only and does not show a nested dashboard. Reservation history still opens the stock-move history list. No inventory calculation, reservation workflow, data or Excel export changes.

## 19.0.1.2.2
Reservations, Buffer Qty, Total Value and Unit are hidden by default on the stock list. Use the column selector to restore them. Saved user preferences can override the defaults. Reserved Qty and Unit Cost retain their original settings. Reservation history remains available from the dashboard.

## 19.0.1.2.0
Upgrade the existing module, restart the Odoo workers and refresh browser assets. The search box shares the toolbar when space permits. Buffer Qty defaults to hidden. Existing personal column preferences may override the default.

Use Reservation history in the overview to see all matching products or Reservations on one product row. The report displays a row per non-draft manual, outgoing or internal move from internal stock, including cancelled moves. Project and customer appear together. Use Group By to group by project and then customer. It uses saved move data, not an immutable log of edits. For individual partial release events use the existing Release History menu. To reserve the same product for different project/customer pairs, create one manual reservation per pair.

## 19.0.1.1.1
Fix confirmation messages, put search on its own row, and hide Project and Customer by default in the stock list. Check existing drafts before retrying failed confirmations.

## 19.0.1.1.0
Replace the previous workspace folder, restart Odoo, upgrade DVZ Stock Workspace and hard-refresh the browser. The summary spans the top of the stock report. When enabled, Customer and Project follow Product. The compact popup defaults to your active company. Select a warehouse in Details if multiple are available and the report does not specify one. Draft header totals show existing warehouse stock and reservations for the selected products. Repeated lines share the same available stock. The confirmation message reports actual quantities for this request only. Accepting a shortage leaves unallocated demand outstanding. Use Retry on the original reservation when stock arrives. The standalone reservation workflow is unchanged.

## 19.0.1.0.1
The search view now inherits stock.product_search_form_view_stock_report directly. The previous build expected a newer classification search extension than the one on staging. The register supplies its own search fields and removes duplicate groups when the newer extension is also present. No SQL changes or data migration are required for this XML correction.

## Installation on staging
Use the current database clone and matching filestore. Confirm the active modules are dvz_product_classification, dvz_inventory_report and dvz_stock_reserve. Do not enable a second reservation engine for the same inventory. If an alternative is installed instead, stop and adapt the form and move bindings first.

Extract dvz_stock_workspace alongside the existing add-ons. Restart Odoo, update Apps and install DVZ Stock Workspace. Refresh assets and open Inventory → Reporting → Stock. For a disposable test database use the normal Odoo launcher with -d TEST_DB -i dvz_stock_workspace --test-enable --test-tags /dvz_stock_workspace --stop-after-init. No migration, auto-reservations, API calls, stock changes or added access grants run on install.

## Controls and data
- Manual Reserve opens a compact dvz.reserve form in a dialog. Without selected products it starts blank. With selected products it proposes one unit per item. Verify quantities, warehouse and project or customer. Confirm & Reserve uses the installed reservation module. Refresh the stock report after completion. Existing Export Inventory Excel remains unchanged, including its workbook layout and permission group.
- On Hand, Reserved Qty and Spare Qty use qty_available, inventory_reserved_qty and free_qty. Spare equals Odoo Free to Use. Buffer is a planning threshold only. It never reduces spare again or reserves stock. Buffer is the sum of active orderpoint minimums in product stock units within the selected warehouse or location context. Check for overlapping rules. No accessible rules gives zero. Treat buffer and allocation details as current data, not historical quantities.
- Department, System and Brand are existing Many2one fields on product.template and stored related Many2one fields on product.product. Edit on the template. The stock list and inventory export use dvz_product_department_id, dvz_product_system_id and dvz_product_brand_id. The older department_id, system_id and brand_id remain intact. The product variant field metadata marks the legacy fields non-groupable and adds a legacy label. The stock search removes matching redundant simple grouping filters. Custom favorites and other third-party views must be checked in staging. No master data is merged.
- Project and Customer are hidden by default. Use the column selector to show them. Read-only computed Many2many tags show distinct accessible values from active internal-source reservations and pending manual requests. Existing stock.move.dvz_project_id and stock.move.dvz_report_customer_id are Many2one. No new party masters or stored product assignments are created.
- Search → Group By → Project or Customer opens a grouped reservation list. Both options use the existing allocation register with native Group By and subgroup by product and unit. The current product search and warehouse scope apply. An empty match remains empty. Use the breadcrumb to return to Stock. Compare quantities only within a common unit. This avoids assigning an entire product balance to every associated project.
- The dashboard counts every accessible product in the current search. Click a card to see the matching products. The colored bars show the fraction of the total in each overlapping category. Use Refresh counts after other users change stock. The summary is for current stock only. The Stock report's Odoo controller and existing buttons stay in place.

## Acceptance tests
Check one user per stock access level. Confirm one Department, System and Brand filter each and verify a product edit against a fresh Excel export. With 20 on hand, 6 reserved and a minimum of 5 expect 14 spare and 5 buffer. Allocate that product across two projects. Check both tags, grouped allocation amounts and release behavior. Cancel an unsaved draft and verify no movement. Verify no cross-company assignments and test warehouse filtering. The included Odoo tests require the installed server. Offline validation cannot verify the live database or OWL rendering.
