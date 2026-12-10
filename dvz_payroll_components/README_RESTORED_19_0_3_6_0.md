# Payroll Components 19.0.3.6.0 — Restore employee allocation and tax configuration

- Reactivates the previously deactivated Employee Benefits / Probation employee tab, employee allocations, Allowance & Deduction Types menus and FBR menu.
- Gives HR managers tax-year approval permissions alongside Payroll Tax Managers, with UI group restrictions.
- Adds expected payroll currency by employee **company country** (Pakistan => PKR, Saudi Arabia => SAR). Does NOT change native wage currency/accounting settings; mismatches are shown as warnings and must be corrected in Odoo company configuration.
- Keeps native Odoo Employee Benefits salary rules and basic proration. Other benefits remain non-prorated by default.

## Important limitations

Legacy employee component allocations belong to the Payroll Components *preview* calculation. Native `dvz_employee_benefits` wage and its nine native Employment Version allowances are paid by the Odoo salary rules. Assigning a benefit in both places may double count its amount in the preview; reconcile manually before production and avoid assigning the same amount twice. Probation salaries are reference fields only; automatic wage changes require Employment Version adjustments. FBR tax must be tested on staging against real salary rules.

## Installation

Backup database, deploy both addon folders, restart Odoo, update Apps List, upgrade Employee Benefits, then Payroll Components. Verify in staging as HR Manager and Payroll Manager; verify no tax-edit access for ordinary employee user.
