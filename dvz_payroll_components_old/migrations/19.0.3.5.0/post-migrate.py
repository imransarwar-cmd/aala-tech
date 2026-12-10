from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name in ('menu_dvz_assignments', 'menu_dvz_components', 'menu_dvz_components_under_hr'):
        menu = env.ref('dvz_payroll_components.' + name, raise_if_not_found=False)
        if menu and menu.exists():
            menu.write({'active': False})
    view = env.ref('dvz_payroll_components.view_dvz_employee_salary_form', raise_if_not_found=False)
    if view and view.exists():
        view.write({'active': False})
    # Previously installed generated BASIC/ALW/DED rules must not double-pay
    # the native Employee Benefits structure after moving the UI.
    rules = env['hr.salary.rule'].search([('code', 'in', ['DVZ_BASIC_ADJ', 'DVZ_ALW', 'DVZ_DED'])])
    for rule in rules:
        if rule.amount_python_compute in (
            'result = payslip.dvz_prorated_basic - rules.BASIC',
            'result = payslip.dvz_allowances',
            'result = -payslip.dvz_deductions',
        ):
            rule.write({'amount_python_compute': 'result = 0.0', 'name': 'Legacy Payroll Component Rule (Disabled)'})
