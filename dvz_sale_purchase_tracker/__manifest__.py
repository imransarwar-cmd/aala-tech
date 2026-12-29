{
    'name': 'DVZ PO Tracker',
    'summary': 'Sales order line coverage, supplier history and filtered Excel reports',
    'version': '19.0.1.0.8',
    'author': 'DigitalVizta',
    'website': 'https://digitalvizta.net',
    'category': 'Purchases',
    'license': 'LGPL-3',
    'depends': ['sale_stock', 'purchase_stock', 'web'],
    'external_dependencies': {'python': ['xlsxwriter']},
    'data': ['tracker.xml'],
    'assets': {'web.assets_backend': [
        'dvz_sale_purchase_tracker/static/src/tracker.js',
        'dvz_sale_purchase_tracker/static/src/tracker.xml',
        'dvz_sale_purchase_tracker/static/src/tracker.scss',
    ]},
    'application': True,
    'installable': True,
}
