{
    'name': 'Aala Project & Customer Stock Reservations',
    'version': '19.0.1.0.0',
    'summary': 'Reserve warehouse stock for projects or customers without confirming a sale order',
    'category': 'Inventory/Inventory',
    'author': 'Aala Tech',
    'license': 'LGPL-3',
    'depends': ['stock', 'project', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'data/sequence.xml',
        'views/reservation_views.xml',
    ],
    'application': True,
    'installable': True,
}
