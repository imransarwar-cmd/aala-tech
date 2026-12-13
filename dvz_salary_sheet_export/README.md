# Aala Tech – Salary Sheet Excel Export (Odoo 19)

Upgrade the existing `dvz_salary_sheet_export` addon to 19.0.1.4.0. It depends on the existing `om_hr_payroll` and `dvz_payroll_components` addons, which are not modified.

## Export
Compute payslips, select them in Payroll → Employee Payslips → Actions → Export Salary Sheet (Excel), or use the same action on a payroll batch. The exporter builds one worksheet per company and exact pay period, with country/currency groups and subtotals on that worksheet. The month comes from the payslip end date.

## Layout and dynamic data
The 27 payroll columns A:AA, grouped headings, borders, colors and subtotal/grand-total styles are taken from `Aala Tech Payroll Sheet - Nov 2026.xlsx`. All columns are visible. Column widths match the October sample by header, with Accommodation retaining the November sample width. All amount cells use their payroll currency code, whole units and parentheses for negatives, as in the original samples. Converted SAR totals show two decimals. Formatting does not change underlying numbers, formulas or exchange rates. No employee data, historic amounts or exchange rates from the template are bundled. No extra salary-rule columns or Rules sheet. Medical and overtime do not have separate columns in this latest template; they are included in the computed NET if present in the payslip. The office expenses section and manually named staffing/payment subgroups are not exported because they are not sourced from payslips.

- A: employee row number; B: employee name; C: joining date from employment version, then employee fallback.
- D: inclusive payroll period days, not a hardcoded 30-day month. E and F: native approved annual and unpaid days. G = E+F; H = D-F (report worked days, not actual attendance check-ins).
- I: wage from payslip employment version; J: appraisal/freeze salary rule; K: GROSS salary rule; L: PF rule.
- M: computed worked-salary rule, or sample reporting formula `K/D*H+L`. N: bank salary rule, or M for Pakistan only. O: taxable-salary rule, or the supplied Pakistan reporting formula `N/1.1`. P: actual FBR tax rule. Q: after-tax salary rule or `N+P`. N is a report proxy when no dedicated bank amount exists. O is a report value, not an override or independent verification of the actual FBR taxable base.
- R:X: arrears, leave encashment, accommodation, fuel, cash, advance, incentive. All read actual computed salary rule totals using explicit code aliases in `models/report_xlsx.py`. No direct duplicate addition of employee benefit assignments. Missing salary rule is a dash; a computed zero is numeric zero. Any new matching rule will appear in its existing column after computing payslips.
- Y: actual computed NET, always authoritative. Z: nominal currency units per SAR, from explicit matching rate salary rule or Odoo's configured rates dated on or before the payslip end date; SAR = 1. AA: actual SAR net rule, or Y/Z. If no historical rate exists or rate access is unavailable, the rate and any dependent amount remain a dash. No historical template rate is reused. The SAR subtotal and grand total are withheld if required converted amounts are missing.
- Monetary subtotals are formulas per country/currency group. The grand total sums only SAR subtotal rows. A NET subtotal is withheld if a payslip has no NET line. The optional benefit subtotals sum the computed values that exist.

## Security and scope
Read-only export with existing access checks and private transient download. Existing salary, FBR, PF, attendance, medical and payroll rules are not modified. As before, nominal amounts follow the employee's configured expected payroll currency (PKR/SAR etc.), not an automatic conversion of the payslip's native company currency. Verify this matches the currency in which the salary was computed. No extra third-party Excel package required on Odoo. The included tests use synthetic records; live Odoo testing is required for deployment.
