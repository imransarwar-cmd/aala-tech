{
    'name': 'DVZ Project Delivery Costing',
    'version': '19.0.2.3.7',
    'summary': 'Project costing with purchased-minus-delivered stock and quantity reference amounts',
    'category': 'Projects/Accounting',
    'license': 'LGPL-3',
    'depends': ['base_setup', 'project', 'sale_stock', 'analytic', 'account', 'purchase', 'dvz_project_purchase_report'],
    'data': [
        'security/ir.model.access.csv',
        'views/project_delivery_cost_views.xml',
        'views/res_config_settings_views.xml',
        'security/rules.xml',
        'views/merged_views.xml',
        'views/merged_cost_summary.xml',
        'views/analytic_account_views.xml',
        'views/project_dashboard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'dvz_project_delivery_cost/static/src/js/cost_action_field.js',
            'dvz_project_delivery_cost/static/src/xml/cost_action_field.xml',
            'dvz_project_delivery_cost/static/src/scss/cost_dashboard.scss',
        ],
    },
    'external_dependencies': {'python': ['xlsxwriter']},
    'installable': True,
    'application': False,
}
