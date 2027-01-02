{
    'name': 'Stock Valuation',
    'version': '19.0.1.4.9',
    'summary': 'Separate Stock Valuation report using inherited Odoo Stock views, configuration, grouping and Excel export',
    'author': 'DigitalVizta',
    'website': 'https://digitalvizta.net/',
    'category': 'Inventory/Inventory',
    'license': 'LGPL-3',
    'depends': ['stock_account', 'purchase_stock', 'dvz_product_classification', 'dvz_stock_workspace', 'web'],
    'external_dependencies': {'python': ['xlsxwriter']},
    'data': ['security/ir.model.access.csv', 'views/report.xml', 'views/native_stock.xml', 'views/purchase_cost.xml', 'views/configuration.xml'],
    'assets': {
        'web.assets_backend': [
            'dvz_stock_valuation/static/src/valuation_export.js',
            'dvz_stock_valuation/static/src/valuation_export.xml',
        ],
    },
    'installable': True,
}
