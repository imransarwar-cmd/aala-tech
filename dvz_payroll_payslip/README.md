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


## v19.0.1.3.7 - header and footer only

The header now places the existing company logo/name on the left and the salary
slip title, month and optional payslip reference on the right. A thin navy divider
separates it from the employee details. The duplicate company heading at the top
right and the separate centred title are consolidated into this header.

The footer groups the existing company name/address on the left and telephone/
email on the right. The existing computer-generated-slip sentence sits beneath
the contact block. No new company or payroll data is introduced.

The employee information, salary table and Net Payable block are unchanged
byte-for-byte from v19.0.1.3.6. The full-width layout, paper format, page margins,
shared font styles, report action, Python models, employee tabs, menus, payroll
calculations, salary-rule mappings and existing migrations are also unchanged.

Replace the existing addon folder, restart Odoo, upgrade
**Aala Tech - KSA & Pakistan Payslips** to **19.0.1.3.7**, then print a fresh PDF.
There is no need to uninstall or change payroll settings.

The preview uses the same values as the uploaded PDF, including its zero totals.
Validation is a local wkhtmltopdf rendering and source comparison; this release
has not been installed into the live Odoo database from this workspace.


## v19.0.1.3.8 - match the supplied reference styling

This release follows the header, footer, title spacing and table-heading colours
in the supplied Asim Iqbal salary-slip reference. It keeps the current A4 layout
and approximately 184 mm printable width; the reference itself uses Letter paper.

- Left-aligned logo at up to 82 x 18 mm, with a 10 mm top page margin.
- Centred 14 pt salary-slip title in the reference light blue (#7A8DC5), with
  generous space above and below it. The month remains dynamic from the payslip.
- Employee Information and salary-table headings use the same reference blue
  (#3B4E87), with their existing white text. Body cells and column layouts stay
  unchanged.
- A native Odoo PDF footer places a thin black rule, bold centred company name,
  address and contact lines near the bottom. Its own reserved page area keeps
  long salary tables clear of it. The bottom page margin is 39 mm, including the
  footer area; the footer rule renders about 35 mm above the paper bottom and
  the last contact line about 13 mm above it in the checked sample.
- The existing signature note remains beneath Net Payable. All company details
  come from the current Odoo company; the reference address and telephone are
  not copied into company records.
- The configured company logo is used first. For Aala-named companies without a
  configured logo, the exact logo image from the supplied PDF is included as a
  report-only fallback, with its original transparency. Other companies without
  a logo retain the company-name fallback. No company settings are modified.

The employee fields, salary rows, amounts, zero-row filtering, Net Payable,
payroll calculations, employee tabs, menus, rule mappings, Python models and
existing migrations remain unchanged from v19.0.1.3.7. The report header/footer,
the two heading fill colours, their title/page spacing, the release version,
this README and the included logo are the only changes.

### Apply this release

Replace the existing `dvz_payroll_payslip` folder with this complete folder,
including its `static` directory. Restart Odoo, upgrade
**Aala Tech - KSA & Pakistan Payslips** to **19.0.1.3.8**, and print a fresh PDF.
Do not uninstall the module.

### Checks

The actual report markup was rendered locally with wkhtmltopdf 0.12.6.1
(patched Qt), its paper-format settings, native footer separation and
representative Odoo report CSS. The normal preview remains one A4 page with
183.89 mm content width. A synthetic three-page slip confirmed that the footer
repeats in its own reserved area without overlapping the salary rows.
The preview uses the same employee/company values as the previous preview,
including zero amounts. XML/Python syntax, preserved body expressions and
unchanged non-report source files were compared before packaging.
These checks do not constitute an upgrade or payroll test on the live database.


## v19.0.1.3.9 - Employment Status on one line

Only the right-hand column widths in Employee Information are adjusted: the
label column is 22% and its value column is 28%, instead of 17% and 33%.
The left-hand columns and overall table width are unchanged. The Employment
Status label also has no-wrap formatting so it stays on one line.

Header, footer, logo, heading colours, title spacing, paper margins, body fonts,
salary table, values, report expressions, Python models, employee tabs, menus,
calculations and existing migrations are unchanged from v19.0.1.3.8.
Upgrade the existing addon to 19.0.1.3.9 and print a fresh PDF. Validation is a
local wkhtmltopdf rendering and source comparison, not a live database upgrade.


## v19.0.1.3.10 - two-column employee details and white salary rows

Employee Information now has two borderless columns: one label and one value
per row. All seven existing fields are retained, including Pay Period. The body
background is white and Employment Status remains on one line.

Salary-table body rows, including totals, are white. The horizontal rules between
ordinary salary items are removed. The vertical column divisions, outer box and
one separator above totals follow the supplied reference. The blue headings,
salary column widths, amounts, formatting and zero-row filtering are unchanged.

Header, footer, logo, title spacing, page size/margins, fonts, Net Payable,
company/employee data expressions, Python models, tabs, menus and payroll
calculations remain unchanged. Only the two report tables, version and this
README are modified from v19.0.1.3.9.

Replace the addon folder, restart Odoo, upgrade to 19.0.1.3.10 and print a fresh
PDF. Validation is a local wkhtmltopdf rendering and source comparison; no live
database upgrade was performed from this workspace.


## v19.0.1.3.11 - employee-label colons and tighter table gap

Each Employee Information label now ends in a space and colon, for example
"Designation :". This applies to Name, Designation, CNIC / ID (or Iqama),
Department, Employment Status, Joining Date and Pay Period.

The margin below "Breakup of salary earned is as under:" is reduced from
7 px to 2 px, bringing the salary table closer to the heading.

Only these label and spacing changes, the version and this README differ from
v19.0.1.3.10. The existing two-column borderless employee details, white salary
rows, column borders, header, footer, fonts, colours and payroll calculations
are preserved.

Replace the addon folder, restart Odoo, upgrade to 19.0.1.3.11 and print a fresh
PDF. Validation uses a local wkhtmltopdf rendering and a source comparison;
no live database upgrade was performed from this workspace.


## v19.0.1.3.12 - four-column layout and Pakistan footer

- Employee Information restores two side-by-side label/value pairs (four physical
  columns), in the order shown in the supplied December 2026 reference. Pay
  Period spans the remaining value columns. Employee details are borderless and
  white; all existing labels, colons and dynamic field values remain.
- Salary breakup retains its three columns and blue header. Only vertical
  borders are shown, including the outside vertical edges; no horizontal row
  rules or total-row separator. All body cells, including totals, are white.
  The separate Net Payable rules are unchanged.
- Employee nationality (the existing employee `country_id.code`, provided in
  `d['country']`) determines the footer: PK prints the supplied Lahore company
  name, address and telephone; other nationalities retain the current dynamic
  Odoo company footer. The report does not change company records.
- Payroll Python logic, models, views, currency logic, report action, logo,
  margins and migrations are unchanged.

Replace the existing addon folder, restart Odoo, upgrade to 19.0.1.3.12,
and print a new payslip. Do not uninstall the module.

Validation: XML/Python syntax, ZIP integrity, source diff and local HTML/PDF
rendering with sample data. No live Odoo or wkhtmltopdf upgrade/render test
was performed; verify a fresh payslip in your Odoo installation.


## v19.0.1.3.13 - two-column employee details and totals

- Employee details use exactly two physical columns. Each cell contains its
  label, colon, and value. The left and right groups retain their order and
  white borderless backgrounds.
- Employee and salary table headings, labels, amounts and the net-pay line
  all use Arial (Liberation Sans fallback), 10 pt, normal weight. Existing
  report title, logo and footer formatting is preserved.
- The salary breakup retains vertical borders and white body cells; the
  Total Pay and Other Earnings row alone adds top and bottom borders.
- Net Payable label has no border. Only its amount has top and bottom
  borders and a light grey (#e6e6e6) background; the amount aligns with
  the deductions column.
- All data expressions, currency and nationality-dependent footer logic,
  payroll models and calculations remain unchanged.

Upgrade the existing module to 19.0.1.3.13 and print a fresh payslip.
Validation: XML and Python syntax, ZIP integrity, and local sample rendering.
Live Odoo/wkhtmltopdf deployment has not been tested.


## v19.0.1.3.14 - inline employee label and value

- Exactly two equal-width columns, with each label and value combined into one inline text entry; no fixed-width labels or separate visual value columns.
- Retains the previous version’s borders, fonts, salary totals and country-specific footer.
- Upgrade the existing module. Local preview and XML/ZIP validation only; live Odoo testing remains pending.


## v19.0.1.3.15 - uniform heavier table typography

- Employee information, salary headings and values, totals and net payable use the same Arial 10 pt weight 600 (semibold requested; actual face depends on installed fonts). Layout, borders, background colours, logo, footer and all payroll logic are unchanged.
- Upgrade the existing addon without uninstalling. Local Chromium sample rendering and ZIP/XML validation only; live Odoo/wkhtmltopdf testing remains pending.


## v19.0.1.3.16 - regular table typography

- Employee information, salary table headings and values, totals and net payable now use Arial 10 pt weight 400 (regular). All other formatting and payroll logic are unchanged.
- Upgrade the existing addon without uninstalling. Local sample rendering and XML/ZIP validation only; live Odoo testing remains pending.


## v19.0.1.3.17 - reference PDF font size

- The supplied April 2026 reference uses approximately 11 pt Arial for employee and salary values. Increase the approved uniform 10 pt table font to 11 pt, retaining weight 400 for all headings, labels, values, totals and net pay. The existing 14 pt title, 11 pt signature disclaimer and 10/8 pt footer sizes remain unchanged.
- Keep the two-column employee layout, borders, backgrounds, footer logic, payroll calculations and all other addon behavior.
- Local sample PDF preview and XML/ZIP validation only; live Odoo/wkhtmltopdf rendering and upgrade have not been tested.


## v19.0.1.3.18 - uniform medium font weight

- Restore the approved 10 pt table and page font size from v19.0.1.3.16. Use weight 500 consistently for both tables, headings, totals and net pay; a 0.15px WebKit text stroke provides subtle extra weight where Arial has no medium face. All layout, borders, footer rules and payroll logic remain unchanged.
