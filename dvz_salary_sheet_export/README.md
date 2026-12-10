# Aala Tech – Salary Sheet Excel Export (Odoo 19)

Install this separate addon after `om_hr_payroll` and `dvz_payroll_components`. It does not replace or edit the installed payroll module.

## Usage
1. Generate/Compute Sheet for the payslips in Odoo first. Draft payslips with computed salary lines and finalized payslips are supported; cancelled or uncomputed payslips are rejected.
2. Payroll → Employee Payslips: select payslips for the required period → Actions → **Export Salary Sheet (Excel)**. The same action is available on payroll batches (all linked slips).
3. Open the downloaded XLSX. One sample-format sheet plus a rule-details sheet are generated for each company, nationality, expected payroll currency and date range. Data is sorted by employee name. Only the selected records are exported.
4. The template's hidden columns remain hidden; unhide them in Excel if needed. The main sheet retains columns A:AB including blank column C and hidden auxiliary tax column AB. Actual salary amounts come from generated `hr.payslip.line.total`, not from inputs or employee benefit assignments. Original sample employee records are not bundled.

## Mapping and behavior
- Main layout retains the supplied title, two-tier headers, merges, order, widths, hidden columns, frozen panes, colors and borders. Currency formatting uses two decimals to avoid concealing halved leave/decimal amounts or labelling KSA values as PKR.
- A–D: sequence, employee name, blank original spacer, joining date from the payslip employment version/contract (fallback to known employee joining field).
- E–I: inclusive calendar period, approved annual leave, unpaid absence, sum of leave days, and period less unpaid absence (as in the sample). Actual attendance, weekends, public holidays and absence are shown separately on the Rule Details sheet from existing worked-day rows.
- J: wage from the payslip's linked employment version; if unavailable it shows `-`, not today's wage.
- K–AA: explicit salary rule code aliases in `models/report_xlsx.py`. Calculated GROSS and NET lines are exported as recorded in Odoo. Missing rules show literal `-`; a calculated zero remains numeric zero. Multiple lines of the same code are summed. Fixed mapping picks the first existing alias, while rule details preserves every computed code.
- N: dedicated worked-salary rule if available; otherwise already-computed BASIC plus signed PF (sample convention); no wage proration or tax recomputation.
- O: only a dedicated bank-salary rule; no guess of cash/bank split. P: explicit taxable-salary rule, or stored FBR monthly taxable-after-medical value if FBR was calculated and its salary line exists. Q: signed computed FBR/tax line; R: explicit after-tax rule, otherwise actual bank salary plus tax when both exist.
- Y: actual NET. Z/AA: SAR amounts use rate 1 if no dedicated rate is present; PKR requires an actual `PKR_PER_SAR` rule (or an actual `NET_SAR` amount); otherwise missing fields remain `-`. No exchange rate is invented. AB mirrors absolute actual tax deduction as in the sample.
- The supplied sample has no Medical/Overtime columns. The companion **Rules** sheet has permanent Medical, Overtime, Meal, Accommodation, and other expected columns. All calculated salary-rule codes, including newly created rules, are also included automatically. Summary alias columns repeat selected rule amounts, so do not add all columns together. If a new rule is calculated under an unrecognized code, it still appears by its exact code and name in rule details. To route a code to an existing fixed main column, extend `MAIN_RULES` aliases (or use the established codes). No new salary rule is created by this addon.
- Amounts are exported nominally, with the expected payroll currency from your custom module; native Odoo currency is shown alongside in Rules. If those currencies differ, verify them against payroll configuration; no implicit conversion is applied.

## Security / unchanged calculations
Only HR managers, the existing Payroll Tax Manager group, and system administrators may export, and Odoo's ordinary access rights/record rules still apply. The download is a private transient binary belonging to the current user. No `sudo()`, no SQL, no public controller, no persistent payroll record changes, no compute calls. FBR formulas, PF, wage, medical divisor, leave and salary rules remain untouched. The only created record is the temporary download. Odoo's transient cleanup removes old files. No third-party Python packages are required.

Local writer tests use synthetic payroll values. Installation and actual record access must be verified on the staging Odoo database.
