"""Retire experimental snapshot UI if an earlier revision was installed.

No business tables, stock moves, product costs or accounting entries touched.
Obsolete transient-model metadata is handled by Odoo's normal module upgrade.
"""
def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_ui_menu SET active = false
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'dvz_stock_valuation' AND model = 'ir.ui.menu'
              AND name = 'snapshot_menu'
        )
    """)
    cr.execute("""
        UPDATE ir_ui_view SET active = false
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'dvz_stock_valuation' AND model = 'ir.ui.view'
              AND name IN ('snapshot_wizard_form', 'snapshot_line_list', 'snapshot_line_search',
                           'snapshot_line_pivot', 'snapshot_line_graph', 'valuation_move_list',
                           'valuation_move_search', 'valuation_cost_history_list', 'valuation_lot_list')
        )
    """)
