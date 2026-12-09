# v2.8 Employee Tab Only

- Use the standard Employees menu and inherited `hr.employee` form.
- Salary Components One2many exists on the standard employee form (name `dvz_employee_salary_components`).
- Deactivate old standalone Employee Salary Setup and Employee Allowance Defaults menus on upgrade.
- Keep model and action XML IDs in database for compatibility, and preserve existing assignments.
- Allowance & Deduction Types and Pakistan FBR Tax Years remain in standard Payroll.
- No changes to `om_hr_payroll`.
