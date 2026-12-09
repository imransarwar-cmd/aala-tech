# DVZ Monthly FBR Payslip Fix (Odoo 19)

This is a **new standalone addon**. Do not replace or edit `dvz_payroll_components` or `dvz_employee_benefits`.

## Why monthly tax can be missing

The base addon stores the computed tax in `hr.payslip.dvz_tax_amount` and an Other Input called `DVZ_FBR`. A salary structure must ALSO contain a working `DVZ_FBR` deduction rule. Some existing rules use `result = -payslip.dvz_tax_amount`; with the om_hr_payroll BrowsableObject salary-rule context this may not resolve the field and may not show a salary-rule line. The extension installs a diagnostic panel on the existing payslip, and an explicit button to create or safely repair that single rule. It reads the actual input row and produces a negative tax line.

## Installation

1. **Back up your staging database**.
2. Keep the original two modules and their folders unchanged.
3. Put only `dvz_fbr_monthly_fix` in the Odoo custom addons path.
4. Restart Odoo, update Apps List, install **DVZ Monthly FBR Payslip Fix**.
5. On a **draft** Pakistan payslip, select the appropriate payroll structure, click **Check / Link FBR Tax Rule**, then **Compute Sheet**.
6. Compare **Calculated Monthly FBR Tax** and the (negative) **FBR Salary Rule Deduction**; check the salary lines and net pay. The two should match in magnitude. The manager button will not overwrite an unknown custom rule.

## Scope and safeguards

- No new menu or employee Payroll tab; only a compact diagnostic group near the existing Other Inputs table.
- No new tax arithmetic: retains your configured PF, medical divisor, FBR slabs and existing `DVZ_FBR` input calculation.
- Only authorized HR Admin, Payroll Tax Manager or system admin can link/fix a rule.
- Does not create zero-value allowance rows or change payroll cutoff dates.
- Does not apply a second tax deduction: reuses the existing `DVZ_FBR` code.
- Existing and custom unrelated salary rules are not touched.
- Unknown custom `DVZ_FBR` rule expressions are rejected with a clear error instead of silently overwritten.
- Native payroll line rendering and actual net-salary calculation must be verified on a staging Odoo 19 database; only static/isolated checks can be run outside your server.
- The requested optional medical divisor method is not itself legal authorization to use it for FBR withholding.

## Reactive previews (v19.0.1.1.0)

- Employee FBR preview updates in the form when PF, medical, or probation eligibility is edited.
- An Employment Version wage change invalidates the employee FBR preview so the next read uses the new native Wage.
- The draft payslip diagnostic panel includes **Live Monthly FBR Tax Estimate** based on the current employee wage and policy and approved slabs, re-evaluated when the employee, period or version changes.
- The separate **Calculated Monthly FBR Tax** and **FBR Salary Rule Deduction** still represent the normal saved payslip/Compute Sheet result. They are not silently changed in an unsaved form.
- Wage changes entered on another form cannot update a different *already-open browser tab* until the view reloads; no new menu, employee tab, or background process is introduced.
- This simplified live estimate annualizes the current wage and is not authoritative for split payroll periods, historical raises, one-time taxable items or tax withheld year-to-date. Compute Sheet remains authoritative.
- Base addons have not been modified.
