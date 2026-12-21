# Validation — version 19.0.2.3.5

## Executed checks

**63 regression tests passed.** Run from the addon directory with:

```bash
python3 -m unittest discover -s tests -p 'test_cost*.py'
```

Covered behavior:

- Product Summary footers total seven quantity columns, three reference amount
  columns and the cost-entry count, alongside the existing Posted Cost total.
  The matching Excel totals preserve signed values and exclude unavailable
  blanks. Allocated Unit Cost has no sum, and repeated source-detail reference
  values are not totalled. Native screen totals cover the loaded page; Excel
  totals cover all exported product rows.
- Actual warehouse on-hand is grouped once per refresh by exact product
  variant, selected company, internal location and company ownership. Reserved
  units are included; negative stock and a known zero are preserved. Inherited
  warehouse/location/date/owner context does not change this stock basis.
- Services and products without inventory tracking have unavailable stock.
  Stock access denial leaves accounting costs usable and adds an explanation.
  Transaction details reuse the product stock snapshot without another query.
- SO, Project PO and Stock amounts multiply the respective quantities by the
  existing allocated unit cost. Detail quantities are converted into accounting
  UoM first. Invalid units/rates produce blanks; zero and negative values are
  retained. These amounts do not change posted cost or apply another percentage.
- Excel includes Stock Qty and the three initially hidden reference amounts,
  retains unavailable values as blanks, and keeps posted-cost totals unchanged.
- All posted project expense allocations are included when opening from an SO,
  including service costs, no-product expenses and products outside project SOs.
  The legacy product-only field does not exclude expenses. Changing the SO
  delivery filter does not change the project cost or Other Expenses subset.
- Other Expenses is a signed subset of Total Posted Cost, counted once by
  analytic source. Its count/subtotal reconcile with the exact records opened
  by its dedicated read-only list and with the Excel expense sheet. Service
  selling prices do not become actual expense amounts.
- Full PO quantity 20 × project allocation 80% = Project PO Qty 16.
  Full received quantity 10 × 80% = allocated received quantity 8. Full original quantities remain available; the unallocated
  ordered 4 units are not assigned to this project.
- Exact analytic account IDs and composite keys, separate analytic plans,
  missing allocation (0%), full allocation (100%), partial percentages without
  normalization, fractional quantities, invalid distribution errors, and
  a later PO allocation change from 80% to 60% after refresh.
- Repeated bills/analytic rows count each original PO quantity once. Several
  POs apply their own percentages before summing compatible units.
- Posted monetary amounts and actual SO delivered quantities are not allocated
  again. Separate bills, credits and source IDs preserve their signed values.
- Unique SO/PO/vendor-bill/customer-invoice counts match the exact document
  IDs opened by each button, including credits and empty states. Several
  cost rows belonging to one PO or bill do not increase its document count.
- Exact PO-line/analytic-line actions, one-record forms and restricted
  multi-record lists, early read-access checks and cross-project SO rejection.
- Quantity normalization, Odoo 19 reference-unit roots, incompatible/missing
  quantities, net-zero accounting quantity, no-product expenses, and repeat
  refresh replacement behavior.
- Generated Excel workbooks reconcile with source totals and retain hidden
  audit quantities, project percentages, document counts, source identifiers,
  code-before-product order, signed refunds, and literal formula-like text.

Framework and packaging checks:

- Twelve client-widget scenarios passed using the actual Odoo 19 field/list
  parsers, optional-column preference logic and object-button action service,
  with mocked lifecycle, XML nodes and RPC transport. Checks covered five list
  architectures and all 30 optional action-field references, exact saved-row
  IDs, copied context, relation labels, empty/unsaved rows, stopped row clicks,
  duplicate-click protection, error reset and saved column preferences.
- Imported the addon against the official Odoo 19 Python runtime and inspected
  its analytic distribution/UoM implementation.
- Five additional method checks against that runtime covered actual Odoo
  AccessError handling during grouped stock reading, propagation of unrelated
  failures, negative/zero stock, services without a stock query, and real Odoo
  UoM conversions for reference amounts.
- Final validation passed for 17 Python files, 8 XML files (including one client
  template), 7 list/search schemas, 8 inherited-view applications, 313 field
  references and 30 object buttons. The 30 optional action fields were checked
  separately through the client parser/widget checks above.
- The Sales Order Project Costing button remains active once, with its
  original action and accounting permissions. Project/Analytic Account
  dashboard buttons are retained.
- Dashboard stylesheet compiles; responsive grid and monetary wrapping were
  reviewed. Existing company/access checks remain in effect.
- Footer number/currency wrapping has a narrowly scoped style override; it
  removes native ellipsis without changing other Odoo lists or column widths.
- ZIP integrity and the single dvz_project_delivery_cost addon root checked.

## Verification limits

A live database registry installation/upgrade was not executed. An isolated
PostgreSQL start was blocked by the execution environment's socket restrictions.
No existing database or service was used or modified.

Browser pixel rendering and live clicks were not executed because the supplied
Chromium launcher had no browser binary. XML, action domains, styling syntax and
responsive rules were checked; this is not a live UI test.

Project PO quantities use each linked PO line's current analytic distribution.
They are reporting shares, not physical inventory reservations or a rewrite of
historical bill allocations. This accounting-based report includes PO lines
linked to its included postings; unbilled/unlinked POs remain outside its scope.
Distinct accounting postings are retained even when the product summary merges
their display rows. Use exact source links to investigate ledger discrepancies.

Project SO discovery retains the addon's existing order-header analytic-account
link. SOs using only line-level analytic distributions do not enter that set;
this can label a goods expense as outside project SO products. Actual posted
expense inclusion still follows the selected analytic account and company.
