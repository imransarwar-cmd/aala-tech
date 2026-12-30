# 19.0.3.8.0 — Remove duplicate Payroll application menu

- Hide the custom top-level `dvz_payroll_components.menu_dvz_payroll_root` menu without deleting it or its records.
- Keep **Allowance & Deduction Types** in the existing **Payroll** application (`om_hr_payroll.menu_hr_payroll_root`).
- Keep **Pakistan FBR Tax Years** in the existing Payroll application, with existing HR Administrator / Payroll Tax Manager restrictions.
- Move **Payroll Tax Previews** under native Payroll; hide legacy duplicate allowance and tax submenu records.
- Existing employee Payroll tab, benefits, probation, PF, salary rules, and tax calculations are unchanged.
- Back up the database, deploy both addon folders, and upgrade `dvz_payroll_components` on staging first.
