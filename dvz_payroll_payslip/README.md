# Aala Tech Payslips — country currency

PK employee country uses PKR; SA uses SAR; other countries use company currency. Existing native wage and payslip totals are assumed to be in company currency. The employee form exposes a converted wage using today’s Odoo rate; editing it writes the equivalent native company-currency wage. PDF conversion uses the payslip end date. Activate PKR and maintain accurate historical exchange rates before use. Odoo may use its default rate if no rate is configured. No tax, accounting, or payroll calculation engine is changed. Report export no longer rejects missing mapping, country, company currency, NET count, or reconciliation differences. Existing rule mapping is honored; unmapped lines are classified by sign and known summary codes are skipped. Review totals before issuing official slips. The employee view integration replaces the first visible native wage field if present; custom views may require an adjustment. Runtime testing is required.

V3.1: Remove unnecessary currency field reference from static employee view. Include currency field beside dynamically displayed wage. Fully stop and restart Odoo before upgrading so new Python fields register. Report logic unchanged.


V3.2: Removes the extra employee Payslip Details tab on upgrade (employee data preserved), formats the report as a professional A4 payslip with readable DejaVu Sans/Liberation Sans fallbacks and consistent spacing, omits zero report rows, and normalizes legacy mojibake such as `â€”` to a plain hyphen in printed labels. No salary formulas, existing other employee tabs, or salary rule mapping have been modified. Validate PDF rendering on the target Odoo/wkhtmltopdf installation.


19.0.1.3.3: PDF-only typography refresh based on supplied salary slip: consistent Arial/Liberation Sans, uniform 11px body text, centered title, blue section headers, aligned amount columns and restrained footer. No changes to Python calculations, salary-rule mappings, or employee form views.


## v19.0.1.3.4
Report-only design change: centered 155 mm body width, consistent single font family, smaller logo, refined tables, spacing, header and footer. No model, payroll field, employee view or calculation changes.


## v19.0.1.3.5
PDF-only width correction: increase centered body to 176 mm, rebalance table and employee columns, prevent Net Payable label wrapping, and tidy vertical rhythm. Existing Python/models, XML views, payroll calculation rules and field mappings unchanged.
