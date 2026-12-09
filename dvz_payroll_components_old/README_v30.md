# Payroll Components & FBR Tax v3.0 — Opening Balances on Employee

- Keeps native Odoo Employee form and om_hr_payroll payslip workflow.
- On **Employees → Salary Components**, Payroll Tax Manager may enter one opening balance record per FBR tax year for each employee.
- Stores Opening Paid Salary, Opening Exempt Salary, Opening Tax Liability (reference only), Opening Tax Withheld (offsets future withholding).
- The payslip loads employee-specific opening balances when employee/date changes and before tax computation.
- Requires the FBR tax year to be **approved**; otherwise fields load as zero and the existing calculation refuses unapproved brackets.
- Does not change `om_hr_payroll` or `dvz_leave_policy` files.
- Does not modify posted payslips or accounting records.
- This package does **not** fix the unrelated `dvz_leave_policy.is_employee_default` database schema mismatch; upgrade that addon in a database backup/test environment.
- The tax engine still needs full end-to-end payroll validation and must prevent historical income double-counting; manually entered Additional YTD must **exclude** salary included in Opening Paid Salary.
