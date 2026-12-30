# Payroll components compatibility build 19.0.3.5.0

- Requires dvz_employee_benefits 19.0.2.1.0 or later.
- Duplicate Employee Benefits menus and employee benefit tab disabled, preserving historical database records.
- The native Employee Benefits module now owns allowance/benefit salary rules and basic salary adjustment.
- Previously generated payroll components BASIC/allowance/deduction salary rules are neutralized when matching the known generated expressions; custom user expressions are preserved and require manual review.
- Existing tax models and payslip preview are retained; these are NOT yet guaranteed to reconcile with native benefits or FBR taxable basis. Do not approve payroll without comparing native payslip totals and tax.
