# Employee payroll layout and salary change workflow

- Contract Details is now the FIRST Payroll nested tab (native contract/wage plus joining and probation controls).
- Salary Reviews is SECOND, followed by Provident Fund, Employee Benefits, and FBR Tax.
- Separate Probation tab removed on successful native Payroll merge.
- The displayed native Contract period remains an employment-version period; it is NOT relabeled to Joining Date because these dates may differ. A clearly labeled Joining Date is displayed in Contract Details and sets probation dates.
- Confirm Probation opens a popup; confirmation creates a pending salary review, without approving or changing wage automatically.
- Manager approval creates a future native Employment Version for an increment. No-raise confirmation does not make a duplicate version.
- Native Employment Version salary changes outside review are logged as Applied audit entries in Salary Reviews. This is audit-only: direct Odoo changes are not approval-controlled by this addon. Avoid editing historical version wage directly.
- Existing reviews, benefits, FBR, PF, and default payroll period preserved.
- Must verify Odoo 19 web view merge, employment versions, wage audit, and payslip behavior on disposable staging database; no live integration testing performed.
