"""Retire the previous optional analytical column before loading its replacement.

The view is reactivated by the XML update. No stock, accounting or product
data is modified; the retired field was non-stored.
"""
def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_ui_view SET active = false
        WHERE id IN (
            SELECT res_id FROM ir_model_data
            WHERE module = 'dvz_stock_valuation'
              AND name = 'native_stock_purchase_value_columns'
              AND model = 'ir.ui.view'
        )
    """)
