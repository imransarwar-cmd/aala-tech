# Payroll sub-tab layout update (19.0.3.13.0)

- Keeps all previous Payroll nested tabs and their order.
- Adds **Contract Details** as the final nested tab.
- Moves existing native Contract Overview / Schedule / Wage content from the top of the Payroll page into Contract Details, using Odoo inherited-view `position=move`.
- Does not duplicate native fields or change any salary calculations, data, or contract values.
- Upgrade only on a staging backup first. The live Odoo 19 combined view has not been validated here.
- If Odoo cannot identify a unique native Payroll page, the migration retains the existing screen rather than deleting content.
