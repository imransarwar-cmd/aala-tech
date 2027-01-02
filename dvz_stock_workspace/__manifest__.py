{
    'name': 'DVZ Stock Workspace',
    'summary': 'Stock report, buffer levels and project or customer allocation controls',
    'version': '19.0.1.4.2',
    'category': 'Inventory/Inventory',
    'license': 'LGPL-3',
    'depends': ['purchase_stock', 'stock_account', 'sale', 'analytic', 'project', 'dvz_inventory_report', 'dvz_product_classification', 'dvz_stock_reserve'],
    'data': ['views/product.xml', 'views/stock.xml', 'views/reserve.xml', 'views/history.xml'],
    'assets': {
        'web.assets_backend': [
            'dvz_stock_workspace/static/src/summary.js',
            'dvz_stock_workspace/static/src/groups.js',
            'dvz_stock_workspace/static/src/history_link.js',
            'dvz_stock_workspace/static/src/summary.xml',
            'dvz_stock_workspace/static/src/stock.css',
        ],
    },
    'installable': True,
    'auto_install': False,
}
