# Odoo 19 changes — 19.0.2.3.6

- Released/Used Stock = project Purchased Qty minus project Delivered Qty (same normalized product UoM). Negative values are retained. This is a project balance, not physical warehouse on-hand.
- Renamed SO Delivered Qty to Delivered Qty; Project PO Qty to Purchased Qty; Allocated Unit Cost to Avg. Cost.
- Renamed Delivered/Purchased/Stock amount reference columns and enabled them by default in lists.
- Hid UoM and Posted Cost fields in costing screens; kept their internal accounting data and calculations.
- Excel export reflects updated headers and hides UoM/posted-cost columns without destroying values.
- Existing dependent addons were not changed.
