# v2.7 Standard Employee Form Fix

The Employee Salary Setup action now opens `hr.view_employee_form` (the standard full Employee form). The previous limited custom employee form is changed into an inherited view that adds only the Salary Components page to the standard form. The existing XML IDs and salary data are retained. No `om_hr_payroll` code or tables are modified.

Update the addon in a test database. Requires that the standard Employee view uses `//sheet/notebook` (verify on installed Odoo 19 fork).
