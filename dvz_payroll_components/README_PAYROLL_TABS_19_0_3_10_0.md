# Payroll tabs redesign — 19.0.3.10.0

This release reorganizes the Employee > Payroll interface into seven sections:

1. Salary & Probation (read-only current official wage, probation and confirmed salary references)
2. Salary Reviews (current/proposed, difference, percentage, approval)
3. Allowances (only allowance component assignments)
4. FBR Tax (Pakistan companies only, HR/Tax Manager access)
5. Deductions (only deduction component assignments, provident fund)
6. Odoo Contract (all existing native Payroll/Contract Overview fields)
7. Salary History (review/audit trail, **not** native effective wage history)

The helper runs at upgrade and dynamically discovers the installed Payroll page.
It safely falls back to a standalone Payroll Setup page if a unique native page
cannot be located. The original native wage and contract fields are preserved.

## Wage workflow

- Set the initial wage of 85,000 in the employee's native Odoo Employment Version.
- Enter probation salary 85,000 and confirmed salary 95,000 on Salary & Probation.
- Create a probation salary review. It defaults to the confirmed salary and the
  day after probation end; current wage comes from the active Employment Version.
- Increase amount and percentage are automatically computed (10,000 / 11.76%).
- Submit; manager uses Approve / Reject with confirmation wizard.
- Approval **does not** alter the native Odoo Wage. HR must still create and
  validate the effective-dated native Employment Version. Do not assume payroll
  updates automatically on the review effective date.

## Deployment

Back up database and addon folders. Install BOTH `dvz_employee_benefits` and
`dvz_payroll_components`; upgrade `dvz_payroll_components` to 19.0.3.10.0 on
staging. Review native Payroll contents and access rights for managers and
ordinary HR users. Inspect the server log for Payroll tab merge warnings.

## Notes

- The FBR tab records opening balances; it does not create new statutory tax
  rates. Existing FBR tax rules remain controlled by the module's approved tax years.
- Allowances and deductions are filtered by their component kind; both save
  into the same existing `dvz.employee.component` model.
- `Salary History` is an audit of salary review proposals, not proof of active
  wage history. Actual wages are maintained in native Odoo Employment Versions.
- Dynamic native Payroll page organization depends on the installed Odoo
  payroll edition. Live view compilation still requires staging validation.
