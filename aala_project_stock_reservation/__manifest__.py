{
    'name': 'Aala Project & Customer Stock Reservations',
    'summary': 'Independent manual reservations and project/customer reservation reports',
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'license': 'LGPL-3',
    'author': 'Aala Tech',
    'depends': ['stock', 'project'],
    'data': [
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'views/reservation_views.xml',
    ],
    'application': True,
    'installable': True,
}
