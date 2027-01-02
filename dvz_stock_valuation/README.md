# Stock Valuation

Avg. Cost uses fully received confirmed PO lines accessible in the active company, across all dates and warehouses, per variant. Net received quantity must meet ordered quantity. Partially received and partially returned lines below that threshold are excluded. Net PO subtotals include discounts and exclude tax. Order currency rates and stock unit conversions are used. This excludes landed costs and invoice differences. This is a purchasing metric, separate from Odoo AVCO. Cost Basis on the product form explains zero values. Check individual variants for multi-variant products.

The report never writes product costs on opening or upgrade. In Inventory → Reporting → Stock Valuation, select products, review Avg. Cost, then click Update Product Cost and confirm. Use a manager with both Purchase and Inventory manager rights, product write access and full PO visibility. A restricted view of PO lines may give an incomplete average. Test one product first and check its valuation history. The update writes standard_price in the current company through the ORM. Odoo can revalue stock. FIFO, individually valued lots, non-stockable items, unchanged prices, zero and missing averages are skipped. Subsequent receipts can change Odoo Cost. No scheduled overwrite is installed.

The effective costing method is a backend filter/grouping facade; the native Cost Method remains available in the optional columns. Native Total Value is summed without substituting a purchase estimate. The native Unit Cost is optional (hidden by default).


## Version 19.0.1.4.5
- Inventory → Reporting → Stock Valuation opens an independent primary view derived from the existing Stock list and search view. It uses the same product records and native stock quantities and valuation, with purchase average, valuation groups and export confined to this report.
- Inventory → Configuration → Stock Valuation controls the report defaults and company costing configuration as before.
- The standard Stock list keeps its inventory and reservation functions. Cost columns are hidden from its column selector by the valuation addon; its original records and native fields are untouched.
- Inventory at Date uses the installed Odoo 19 stock.quantity.history wizard; the valuation context routes the result back to the valuation list and search view. Normal Stock still uses the native date action.
- Replaced the unsupported browser modifier function with context conditions that require only list indexing/comparison and boolean expressions. The cost-update operation additionally enforces single-company scope on the server.
- The report opens for the current company. This avoids mixing currencies or company-dependent costing methods.

## Deployment
Use dvz_stock_workspace 19.0.1.4.3 (from the previous split package). If not installed yet, update both addon folders and upgrade both together. Otherwise, replace the valuation folder and upgrade only dvz_stock_valuation. Restart Odoo and refresh web assets. Back up and test in staging before production. Test both menus, current and historical views, filters, group totals and Excel export. No revaluation, inventory movement or product cost changes occur during upgrade.


## Version 19.0.1.4.6 — report loading
The Reporting menu now opens a standard window action with a plain literal context, an explicit list view binding and no forced grouping or costing filter. The action does not override the global action-loading API. The list and search views explicitly inherit the installed Workspace views, and the stock dashboard is suppressed only on Stock Valuation to avoid extra background requests. The existing company-specific method and grouping preferences still apply when using Open Stock Valuation from the Configuration screen. The ordinary Stock action is unchanged. For official single-company valuation, select only the intended company before opening the menu; the configuration button explicitly uses its selected company. No stock balances, accounting values or product costs are modified by the update.

## Version 19.0.1.4.7 — valuation layout
The Export Valuation button uses the native Odoo control-panel additional-actions slot; it no longer occupies the list-content flex area. The existing purchase Avg. Cost, On Hand, and native Total Value are mandatory adjacent columns in the current valuation report. Historical reports show the native date-context valuation unit cost instead of the present-day PO average. The report is intended for a single selected company; when multiple companies are active the displayed purchase average remains the current company's metric and Excel omits that reference average. The explicit cost-update operation still rejects multi-company scope on the server. The normal Stock list and its buttons are unchanged. No cost or valuation formula, stock quantity, or accounting entry is changed by this layout update.

## Version 19.0.1.4.8 — valuation action menu
Export Valuation no longer adds a separate toolbar or list-content button. It appears in the native gear menu beside Stock Valuation for all matching products, and in the native Actions dropdown when records are selected. Both use the existing active list controller to preserve selections, filters, grouping, company and date context. The entry is confined to the Stock Valuation list and users with the existing manager-only report marker; the export backend retains its own access enforcement. All other UI, columns, calculations and existing stock functionality are unchanged. Refresh web assets after upgrading.

## Version 19.0.1.4.9 — correct reporting value

- Current Stock Valuation shows the same Avg. Cost as before, followed by On Hand and Total Value. Total Value is a read-only, non-stored estimate: the displayed two-decimal purchase average multiplied by the existing on-hand quantity, rounded in the current company currency.
- The native Odoo total_value field and all valuation logic remain intact. It is available as the optional hidden Native Valuation column and as a separate Excel column for reconciliation.
- Inventory at Date uses native historical unit cost and historical total_value, not current purchase prices. Group totals and Excel use the same report values, while keeping the separate native valuations.
- The current report/Excel estimate is based on the current company's PO average, even if a mixed-company quantity scope is selected. Select one active company for meaningful results. The estimate is not Odoo accounting valuation or an AVCO/FIFO computation.
- No product prices, stock quantities, valuation history, accounting entries or other addon folders are modified by the upgrade. The existing explicit Update Product Cost action still requires user confirmation.
