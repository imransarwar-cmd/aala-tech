# 19.0.2.3.8 — UoM optional column fix

- Product Summary and Cost Source list UoM columns now use `optional="hide"` instead of `invisible="1"`. Users may enable them with the list column selector.
- UoM field data was never removed or reset; the existing Many2one values remain available.
- Auxiliary SO/PO/Stock UoM fields remain technical (column-invisible) in list views to prevent blank extra columns.
- All prior labels, costing calculations, and hidden Accounting Qty/Posted Cost settings retained.
