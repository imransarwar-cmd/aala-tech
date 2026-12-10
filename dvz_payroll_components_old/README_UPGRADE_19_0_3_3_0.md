# Payroll Components upgrade 19.0.3.3.0

## Implemented

- **Basic salary only**: proration in DVZ payslip preview is `contract wage × payable calendar days ÷ days in payslip period`. The native contract wage is not overwritten.
- **Optional native BASIC reconciliation**: Payroll Tax Manager's existing **Configure Tax Rules** button now installs `DVZ_BASIC_ADJ`, a rule after native `BASIC` and before `GROSS`. It adjusts native BASIC to the DVZ prorated result. The salary structure must contain native `BASIC`, `GROSS`, `NET` and expected rule categories. Existing rule definitions are preserved.
- Every allowance/deduction defaults to **no proration**. For each component choose fixed amount, % full basic, % prorated basic or % of gross. The latter is calculated after other allowances and uses the gross **before its own application**; multiple gross-percent components are order-dependent.
- Choose default frequency Every Payroll or Only Once at component level; employee assignments can override it. One-time consumption now tracks **the employee assignment**, not merely the component code, after a payslip leaves draft/cancel.
- Employee component selection fills default amount and frequency. Taxable allowances increase taxable income; exempt allowances do not. Approved pre-tax deductions reduce taxable income; post-tax deductions do not.
- Employee Payroll tab includes probation dates/status, reference probation and confirmed salary, and PF percentage/eligibility policy fields.

## Limits and operational precautions

- **Probation / reference salaries do not automatically change the contract wage**; effective-dated wage changes must be entered into the standard Employment Version/Contract. PF percentages/policy fields are *reference settings*: create a PF_EMPLOYEE component assignment for deduction. This avoids duplicate PF with existing native inputs.
- The native payroll structure is third-party `om_hr_payroll`; installing the BASIC adjustment must first be tested in a staging database using your actual native BASIC/GROSS/NET rule logic. A custom native BASIC rule or nonstandard category grouping may need a site-specific adaptation.
- Existing confirmed payslips remain unchanged. No live Odoo database validation is performed in this offline package.
- One-time component is consumed after the payslip is confirmed/non-draft and not canceled. Verify the salary-rule configuration and the taxable classification with your payroll accountant.
- **Avoid duplicate input entries**: components already entered into native Other Inputs should not also be assigned in DVZ salary components.
- The prior manually configured payroll period dates remain unchanged. This package does not silently enforce a new payroll-period calendar.

## Upgrade

1. Back up the Odoo database and existing addon.
2. Replace addon folder `dvz_payroll_components` with this folder.
3. Restart Odoo and upgrade the module via Apps or `-u dvz_payroll_components`.
4. Confirm Allowance & Deduction Types shows Default Frequency, Calculation and Proration fields.
5. Select a test employee: 85,000 salary, 20 payable days / 30; verify prorated basic 56,666.67 and fixed allowances unaffected.
6. On a staging payslip, use **Configure Tax Rules** only after checking native salary structure; verify native payslip BASIC/GROSS/NET and DVZ preview agree.
7. Check taxable allowances, a pre-tax deduction (if legally eligible), percent modes, and one-time assignment after completion/cancel.
