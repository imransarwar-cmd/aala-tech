{
    'name': 'DVZ Project Costing - All SO Lines',
    'summary': 'Expandable sales order lines and saved Excel column templates',
    'version': '19.0.1.2.0',
    'category': 'Sales/Sales',
    'license': 'LGPL-3',
    'depends': ['dvz_project_delivery_cost', 'sale_stock', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'security/template_rules.xml',
        'views/export_template.xml',
        'views/line_details.xml',
        'views/all_so_lines.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dvz_project_so_lines/static/src/js/expandable_lines.js',
            'dvz_project_so_lines/static/src/xml/expandable_lines.xml',
            'dvz_project_so_lines/static/src/scss/expandable_lines.scss',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
