# Employee Payroll Tab Consolidation (19.0.3.7.0)

This release changes **employee form presentation only**. It does not remove or
rename employee fields, salary rules, allowance assignments, FBR opening balances,
or historical records.

During Odoo module install/upgrade, the helper reads the **actual combined**
`hr.employee` form and locates its existing `Payroll` and `Payslip Details` pages.
It then places the current employee benefit and probation sections inside the
existing Payroll page and hides the Payslip Details page. The obsolete separate
Benefits & Probation tab no longer displays after a successful merge.

The moved fields are:
* Expected payroll currency and company warning
* Probation status, start/end dates, probation and confirmed salary
* PF enablement, percentage, and post-probation eligibility
* Employee-specific allowance/deduction allocations (fixed/percentage,
  recurrence, tax treatment, optional proration)
* Annual FBR opening balances (restricted by existing HR Manager/Tax Manager roles)

It deliberately preserves native Wage, Salary Structure, Contract Overview,
standard Payroll currency, and existing salary rules. It does not implement
new salary algorithms or change the official wage when probation ends.

## Deployment

1. Back up your database and run this release on staging.
2. Deploy both addon folders from the bundle (employee_benefits is unchanged).
3. Restart the server and upgrade `dvz_payroll_components` to 19.0.3.7.0.
4. Open Employees > an employee > Payroll. Verify all sections and record values.
5. Check with an HR Admin and Payroll Tax Manager account to confirm FBR access.

## Environment compatibility

The built-in Payroll page originates from the installed Odoo payroll edition,
not the community `hr` base view. The installer identifies its real XML node
at runtime to avoid a guessed XPath. If the page cannot be found, the installer
keeps the Benefits & Probation tab rather than risk a broken employee form.
There is no live Odoo instance connected here; installation and real form view
compilation on your database remain to be tested.
