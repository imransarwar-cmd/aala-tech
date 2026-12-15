{
    'name': 'DVZ Project Costing - All SO Lines',
    'summary': 'Product Summary columns per sales order line, with a separate Excel download',
    'version': '19.0.1.1.0',
    'category': 'Sales/Sales',
    'license': 'LGPL-3',
    'depends': ['dvz_project_delivery_cost', 'sale_stock', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'views/line_details.xml',
        'views/all_so_lines.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
