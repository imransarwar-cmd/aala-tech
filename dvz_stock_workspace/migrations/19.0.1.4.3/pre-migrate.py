"""Transfer non-stored purchase-cost field ownership to Stock Valuation.

The old valuation child view targets a column that is about to move.
Deactivate that child before the workspace view changes; the valuation XML
reactivates the same view with its new anchor. No business rows or costs
are updated.
"""
FIELD_XMLIDS = (
    'field_product_product__dvz_po_average',
    'field_product_product__dvz_po_basis',
    'field_product_template__dvz_po_average',
    'field_product_template__dvz_po_basis',
)


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        SELECT state FROM ir_module_module
        WHERE name = 'dvz_stock_valuation'
          AND state IN ('installed', 'to upgrade', 'to install')
    """)
    if not cr.fetchone():
        # Workspace can be used without the separate valuation addon.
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
    cr.execute("""
        SELECT src.id, src.name, src.res_id, dst.id, dst.res_id, dst.model
        FROM ir_model_data src
        LEFT JOIN ir_model_data dst
          ON dst.module = 'dvz_stock_valuation' AND dst.name = src.name
        WHERE src.module = 'dvz_stock_workspace'
          AND src.model = 'ir.model.fields'
          AND src.name IN %s
    """, (FIELD_XMLIDS,))
    for source_id, name, source_res_id, target_id, target_res_id, target_model in cr.fetchall():
        if target_id:
            if target_res_id != source_res_id or target_model != 'ir.model.fields':
                raise RuntimeError('Conflicting field XML ID during costing transfer: %s' % name)
            # Both XML IDs already point to the same field. Keep the valuation ID.
            cr.execute("DELETE FROM ir_model_data WHERE id = %s", (source_id,))
        else:
            cr.execute("""
                UPDATE ir_model_data SET module = 'dvz_stock_valuation'
                WHERE id = %s
            """, (source_id,))
