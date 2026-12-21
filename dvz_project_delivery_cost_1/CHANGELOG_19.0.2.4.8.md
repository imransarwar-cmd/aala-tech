# 19.0.2.4.8 — Description and SAR reference alignment

- In Product Summary and Cost Details exports, renamed the visible Product Description heading to Description without changing the underlying field or its data.
- In the Odoo Product Summary list, changed the displayed heading to Description (the secondary Description column remains in its same reference position).
- Changed every Product Summary monetary heading from In SR to In SAR, in Odoo and the XLSX export.
- XLSX currency amounts remain prefixed by SAR in all five sheets; export now fails with a clear message if the underlying project currency is not SAR, avoiding misleading currency labels.
- Preserved all five reference worksheet names and sequence: Product Summary, Cost Details, Other Expenses, Summary, Customer Invoices.
- Preserved 39-column Product Summary order, merged group headings, quantitative/reference formulas, accounting posted-cost values and existing hidden Receipt Amount extension.
- No database schema changes. Live Odoo staging validation is still required.
