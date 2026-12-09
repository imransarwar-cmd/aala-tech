{
    'name': 'DVZ Monthly FBR Payslip Fix',
    'version': '19.0.1.1.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Live PF, medical and wage tax estimates plus native DVZ_FBR deduction-rule diagnostics',
    'author': 'Aala Tech',
    'license': 'LGPL-3',
    'depends': ['dvz_payroll_components', 'om_hr_payroll'],
    'data': ['views/payslip_views.xml'],
    'post_init_hook': 'post_init_hook',
    'application': False,
    'installable': True,
}
