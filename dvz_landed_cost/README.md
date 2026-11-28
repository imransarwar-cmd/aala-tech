# Landed Cost & Inventory Valuation — Odoo 19
Independent implementation of a product-wise weighted landed-cost summary. Install stock_landed_costs, enable Landed Costs, open Inventory > Operations > Landed Costs, select transfers and add charges, then Compute Landed Summary. The draft button recomputes native allocations (manual adjustments will be replaced). Validation remains native and refreshes the summary. Posted documents can be summarized without recomputing their allocations. Amounts use native company-currency valuation adjustments. Multiple charges do not duplicate the original move value or quantity. No change to product costing methods or direct write to standard_price. Not a historical or on-hand AVCO report. No integration with the separate inventory report addon. Test on staging; Odoo runtime installation has not been tested.


19.0.1.1.0 — Costing configuration

Inventory > Configuration > Costing Methods opens native category settings. Select Standard Price, Average Cost (AVCO), or FIFO; an unset category override uses the company default. Inventory > Reporting > Inventory Cost Valuation displays native product costing method, on-hand quantity, valuation per unit and inventory value for the active company. Landed Cost Summary remains a weighted selected-transfer summary for eligible AVCO/FIFO products only. Standard Price does not support native landed cost posting. No automatic category changes, manual cost writes or accounting overrides are performed. Existing artwork is retained; update screenshots after live installation.

## Technical rename
New installations use `dvz_landed_cost`. If the previous technical module is installed, do not install this alongside it or uninstall it without a backup; migrate the module identity and external ID namespace first on staging.
