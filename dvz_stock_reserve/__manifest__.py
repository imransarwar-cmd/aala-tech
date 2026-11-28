{
    'name': 'Stock Reserve',
    'summary': 'Project and customer stock reservation with project/customer reservations, reporting and controlled deliveries and partial releases',
    'version': '19.0.1.11.0',
    'category': 'Inventory/Inventory',
    'license': 'LGPL-3',
    'author': 'Aala Tech',
    'depends': ['stock', 'project', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'views/reservation_views.xml',
    ],
    'application': True,
    'installable': True,
}
