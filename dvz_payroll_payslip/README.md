# Aala Tech Payslips — country currency

PK employee country uses PKR; SA uses SAR; other countries use company currency. Existing native wage and payslip totals are assumed to be in company currency. The employee form exposes a converted wage using today’s Odoo rate; editing it writes the equivalent native company-currency wage. PDF conversion uses the payslip end date. Activate PKR and maintain accurate historical exchange rates before use. Odoo may use its default rate if no rate is configured. No tax, accounting, or payroll calculation engine is changed. Report export no longer rejects missing mapping, country, company currency, NET count, or reconciliation differences. Existing rule mapping is honored; unmapped lines are classified by sign and known summary codes are skipped. Review totals before issuing official slips. The employee view integration replaces the first visible native wage field if present; custom views may require an adjustment. Runtime testing is required.

V3.1: Remove unnecessary currency field reference from static employee view. Include currency field beside dynamically displayed wage. Fully stop and restart Odoo before upgrading so new Python fields register. Report logic unchanged.


V3.2: Removes the extra employee Payslip Details tab on upgrade (employee data preserved), formats the report as a professional A4 payslip with readable DejaVu Sans/Liberation Sans fallbacks and consistent spacing, omits zero report rows, and normalizes legacy mojibake such as `â€”` to a plain hyphen in printed labels. No salary formulas, existing other employee tabs, or salary rule mapping have been modified. Validate PDF rendering on the target Odoo/wkhtmltopdf installation.


19.0.1.3.3: PDF-only typography refresh based on supplied salary slip: consistent Arial/Liberation Sans, uniform 11px body text, centered title, blue section headers, aligned amount columns and restrained footer. No changes to Python calculations, salary-rule mappings, or employee form views.


## v19.0.1.3.4
Report-only design change: centered 155 mm body width, consistent single font family, smaller logo, refined tables, spacing, header and footer. No model, payroll field, employee view or calculation changes.


## v19.0.1.3.5
PDF-only width correction: increase centered body to 176 mm, rebalance table and employee columns, prevent Net Payable label wrapping, and tidy vertical rhythm. Existing Python/models, XML views, payroll calculation rules and field mappings unchanged.


## v19.0.1.3.6 - full printable width

This release corrects the PDF width and typography only.

- The report fills the printable A4 width: approximately 184 mm with the existing
  13 mm left and right paper margins. The 155/176 mm inner width caps are removed.
- Each payslip uses Odoo's native article wrapper so PDF generation receives a
  complete HTML document and the report assets.
- Smart shrinking is disabled on this report's own paper format. Extra Bootstrap
  container padding is reset only for this report action.
- Body and salary-table text use 10 pt Arial/Liberation Sans with explicit table
  inheritance; headings remain 12/14 pt and footer text 9 pt. Existing colours,
  section order, displayed values and report expressions are preserved.
- Python models, employee forms/tabs, menus, salary calculations, currency logic,
  rule mapping and existing migrations are byte-for-byte identical to v19.0.1.3.5.

### Upgrade

1. Replace the existing `dvz_payroll_payslip` folder with the folder from this ZIP.
   Ensure the same module is not duplicated in another addons path.
2. Restart Odoo and upgrade **Aala Tech - KSA & Pakistan Payslips** in Apps.
3. Confirm the installed version is **19.0.1.3.6**.
4. Print a fresh **Aala Tech Salary Slip (KSA / Pakistan)** PDF from the payslip.
   A previously downloaded PDF retains its original layout.

Do not uninstall the module. No data migration or additional addon is required
for this width correction.

### Validation and limits

The actual report markup was rendered locally with wkhtmltopdf 0.12.6.1 (patched
Qt), the XML paper-format settings, and representative Odoo report/reset CSS.
The uploaded sample's values were used for the layout preview, including its
zero totals. The older v19.0.1.3.4 markup reproduced its 123.93 mm table width;
the new markup measured 183.89 mm, with approximately 13 mm side margins.
A separate fixture with long names/job titles and large amounts was checked for
clipping. Python/XML syntax, report IDs, QWeb expressions, ZIP integrity and
the unchanged non-report source files were also checked.

These are local render/source checks, not a live Odoo database upgrade or a
payroll calculation test. Custom inherited report views or paper-format changes
in a live database can affect the final result.
