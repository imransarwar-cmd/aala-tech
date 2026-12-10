{
    'name': 'Aala Tech - Salary Sheet Excel Export',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Read-only export of computed payslips using the supplied salary sheet layout',
    'author': 'Aala Tech',
    'license': 'LGPL-3',
    'depends': ['om_hr_payroll', 'dvz_payroll_components'],
    'data': ['security/ir.model.access.csv', 'data/export_actions.xml'],
    'installable': True,
    'application': False,
}
