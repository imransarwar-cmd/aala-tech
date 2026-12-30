# Payroll v19.0.3.26.0 — zero inputs, FBR visibility and period defaults

This is a targeted patch built on the supplied v19.0.3.25.0 ZIP. Existing Payroll menus, employee sub-tabs, and salary history code are preserved.

1. Do not generate zero-value native Employee Benefits Other Inputs on employee selection or Compute Sheet. A migration removes old zero-valued custom `DVZ_` inputs **on draft payslips only**. All nonzero and finalized payslip inputs remain untouched.
2. Remove a naming collision between two tax calculation actions. The salary-rule integration invokes `_dvz_calculate_employee_fbr`, using the employee-level medical divisor and PF settings, and writes a single positive `DVZ_FBR` input for visibility while the salary rule deducts the tax once through its negative expression. No separate tax cash deduction is generated.
3. When a Pakistan-nationality employee is used and no `DVZ_FBR` salary rule is linked, Compute Sheet raises a clear error rather than posting a payslip without FBR withholding. HR Administrator or Payroll Tax Manager links it using **Link FBR Tax Salary Rule** on the draft payslip. Recompute afterward.
4. New payslips/batches retain their 26th–25th `default_get`. When the native employee onchange replaces an unsaved new payslip's dates with a standard complete calendar month, the addon restores the equivalent 26th–25th period. Saved records and non-calendar manual periods remain unchanged.

**Tax limitation**: The user-selected PF-and-1.10 medical method is a payroll-spreadsheet projection, not automatic proof of a lawful FBR exemption. The simplified 12-month annualization is used only when this alternate method is enabled and no prior income/withholding balances are supplied; it does not reconstruct actual salary history. Actual FBR withholding and FX differences require accounting review.

Test in a staging Odoo 19 database. This package was only statically validated and isolated-calculation tested, not installed in a running Odoo server.
