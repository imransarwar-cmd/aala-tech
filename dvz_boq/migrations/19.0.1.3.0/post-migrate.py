from odoo import api, SUPERUSER_ID

def migrate(cr, version):
    # Only copy verified Sales links. Do not trigger a write back to the quotation.
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False})
    boqs = env['dvz.boq'].search([('sale_id', '!=', False), ('brand_ids', '=', False)])
    for boq in boqs:
        for brand in boq.sale_id.brand_ids:
            cr.execute("""
                INSERT INTO dvz_boq_brand_rel (boq_id, brand_id)
                VALUES (%s, %s) ON CONFLICT DO NOTHING
            """, (boq.id, brand.id))
    boqs.invalidate_recordset(['brand_ids'])
