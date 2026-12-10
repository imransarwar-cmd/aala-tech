# FBR annual preview visibility correction — 19.0.3.23.0

- Root cause: tools/employee_benefits_source.py retained old Opening FBR Balances markup. A tab-merge upgrade reconstructed the old FBR tab.
- The current FBR tab shows Annual Salary, Annual Taxable Salary, and Estimated Annual FBR Tax (approved slabs only).
- No opening paid salary, opening liability, or opening withholding fields appear in the Employee FBR tab. Their database storage and reconciliation logic remain intact.
- The merge now uses current release XML and is rerun from the new post-migration.
- No changes to benefits, salary reviews, payroll-period, or PF default policy.
- Example: 95,000 basic, PF 5% enabled, medical divisor 1.10 enabled => adjusted monthly taxable 82,045.45; annual salary 1,140,000; annual taxable preview 984,545.45.
- Financial note: divisor method is only a spreadsheet-style comparison, not verified statutory medical/PF deduction.
- On a live database: upgrade on staging, confirm the FBR tab, and test tax years, payslips, and combined views.
