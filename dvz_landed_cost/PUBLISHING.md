# Publishing checklist

- Install on clean Odoo 19 Community and test permissions, multi-company behavior, multiple transfers, negative adjustments and validation.
- Replace illustrative preview with real English screenshots.
- Confirm publisher brand and support email; no support address or website invented.
- Current manifest has no price, so listing is free. Decide price and license before publishing.
- Commit module folder in a Git repository on a 19.0 branch and register repository at https://apps.odoo.com/apps/upload.
- Review https://apps.odoo.com/apps/vendor-guidelines.


19.0.1.1.0 — Costing configuration

Inventory > Configuration > Costing Methods opens native category settings. Select Standard Price, Average Cost (AVCO), or FIFO; an unset category override uses the company default. Inventory > Reporting > Inventory Cost Valuation displays native product costing method, on-hand quantity, valuation per unit and inventory value for the active company. Landed Cost Summary remains a weighted selected-transfer summary for eligible AVCO/FIFO products only. Standard Price does not support native landed cost posting. No automatic category changes, manual cost writes or accounting overrides are performed. Existing artwork is retained; update screenshots after live installation.
