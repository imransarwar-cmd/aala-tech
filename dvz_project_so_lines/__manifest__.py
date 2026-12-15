{
    'name': 'DVZ Project Costing - All SO Lines',
    'summary': 'Separate read-only sales order lines with delivery references and a separate detail window for each row',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'license': 'LGPL-3',
    'depends': ['dvz_project_delivery_cost', 'sale_stock', 'web'],
    'data': [
        'views/line_details.xml',
        'views/all_so_lines.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
