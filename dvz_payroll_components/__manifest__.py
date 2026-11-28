{
    'name': 'Payroll Components & FBR Tax',
    'version': '19.0.3.2.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Existing payslip Other Inputs, native Worked Days and Pakistan FBR salary tax',
    'author': 'Aala Tech',
    'license': 'LGPL-3',
    'depends': ['hr', 'hr_attendance', 'hr_holidays', 'om_hr_payroll'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/salary_components.xml',
        'views/payroll_views.xml',
        'data/fbr_2027.xml',
        'views/payslip_integration_views.xml',
    ],
    'application': False,
    'installable': True,
}
