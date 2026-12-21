# Safe Upgrade 19.0.2.4.12

This build specifically avoids running the historical stock-move backfill during the addon upgrade and removes the automatic stock.move `_action_done` hook added in 19.0.2.4.11. The completed-delivery fallback logic remains available through existing administrator sync actions. Existing costing formulas, views, menus, access rules and records have not been intentionally changed.

**Important:** The database foreign-key error `stock_reference_move_rel_move_id_fkey` may originate from Odoo stock migrations or other addons. Removing the backfill is a targeted isolation measure, not a confirmed root cause. Never remove the constraint or delete stock-reference links directly.

1. Back up the database.
2. Install this module on a copy of the database and upgrade it.
3. If the failure remains, capture the full Odoo server traceback starting with the first relevant exception and the executed SQL statement if available.
4. Only after a successful upgrade, run the existing manual delivery-costing backfill (administrator action) and review results.
