# Nationality-selected payroll currency, v19.0.3.15.0

- Pakistan nationality (`hr.employee.country_id`) suggests PKR.
- Saudi Arabia nationality suggests SAR.
- Other/blank nationality falls back to company currency.
- An explicit mismatch warning is shown when the company wage/accounting currency differs.
- This **does not** convert/relable Odoo's native Wage, change `res.company.currency_id`, or rewrite payslips. Native Odoo uses company payroll settings and salary structure localization, so proper per-employee currency payments require a separately validated accounting/payroll extension.
- The warning is intentional to prevent a gross amount recorded in SAR being incorrectly treated as PKR.

Test on staging with employees of both nationalities under a Saudi company; check the warning and actual payslip currency before running payroll.
