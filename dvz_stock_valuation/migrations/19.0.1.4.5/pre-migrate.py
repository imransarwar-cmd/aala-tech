"""Detach old global valuation view extensions before replacing their parents."""
def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_ui_view SET active = false
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'dvz_stock_valuation' AND model = 'ir.ui.view'
              AND name IN ('native_stock_valuation_columns',
                           'native_stock_purchase_value_columns',
                           'native_stock_valuation_search')
        )
    """)
