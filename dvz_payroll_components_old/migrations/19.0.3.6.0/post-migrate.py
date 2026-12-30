from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid in ('menu_dvz_payroll_root', 'menu_dvz_assignments', 'menu_dvz_components', 'menu_dvz_components_under_hr'):
        menu = env.ref('dvz_payroll_components.' + xmlid, raise_if_not_found=False)
        if menu and menu.exists():
            menu.write({'active': True})
    view = env.ref('dvz_payroll_components.view_dvz_employee_salary_form', raise_if_not_found=False)
    if view and view.exists():
        view.write({'active': True})
