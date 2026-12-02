# Merged delivery costing

One addon: dvz_project_delivery_cost. Existing extension code is consolidated.

If the extension has NEVER been installed, replace base addon, restart and upgrade base (or install on fresh DB).
If extension is installed, back up and stop Odoo. Do NOT uninstall either addon. Use official Odoo upgrade-util and run the supplied scripts/merge_extension.py as a pre-upgrade script with -u dvz_project_delivery_cost --stop-after-init. Verify upgrade-util merge_module signature in your environment. Keep old extension source available until migration completes; remove it only after verifying it is no longer installed. Test on a copy first.

No automatic stock hooks are imported. Explicit synchronization reads completed moves and creates/updates only costing records. No historical stock deletion is performed. Existing base legacy migration scripts are retained. Delivery report is sales value, not inventory cost. Project Costing uses posted expense analytic entries; no PO commitments or unallocated valuation. No runtime validation. The stock foreign-key installation error cannot be diagnosed without server traceback.
