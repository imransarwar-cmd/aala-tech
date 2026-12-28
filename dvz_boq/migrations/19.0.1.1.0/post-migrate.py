def migrate(cr, version):
    # Seed headers from the already-linked quotation. Never modify order data.
    cr.execute("""
        INSERT INTO dvz_boq_department_rel (boq_id,department_id)
        SELECT b.id,r.department_id FROM dvz_boq b
        JOIN dvz_sale_order_department_rel r ON r.sale_order_id=b.sale_id
        ON CONFLICT DO NOTHING
    """)
    cr.execute("""
        INSERT INTO dvz_boq_system_rel (boq_id,system_id)
        SELECT b.id,r.system_id FROM dvz_boq b
        JOIN dvz_sale_order_system_rel r ON r.sale_order_id=b.sale_id
        ON CONFLICT DO NOTHING
    """)
    cr.execute("""
        UPDATE dvz_boq AS b SET brand_id=s.dvz_brand_id FROM sale_order s
        WHERE b.sale_id=s.id AND b.brand_id IS NULL AND s.dvz_brand_id IS NOT NULL
    """)
