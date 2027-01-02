{
    "name": "DVZ Aala Tech CRM Dashboard",
    "version": "19.0.1.1.0",
    "summary": "Aala Tech CRM V4 dashboard using live CRM leads and opportunities",
    "author": "DigitalVizta",
    "website": "https://digitalvizta.net",
    "license": "LGPL-3",
    "category": "Sales/CRM",
    "depends": ["crm", "web"],
    "data": ["views/dashboard.xml"],
    "assets": {
        "web.assets_backend": [
            "dvz_crm_dashboard/static/src/demo_data.js",
            "dvz_crm_dashboard/static/src/chart_data.js",
            "dvz_crm_dashboard/static/src/dashboard.js",
            "dvz_crm_dashboard/static/src/dashboard.xml",
            "dvz_crm_dashboard/static/src/dashboard.scss",
        ],
    },
    "installable": True,
    "application": False,
}
