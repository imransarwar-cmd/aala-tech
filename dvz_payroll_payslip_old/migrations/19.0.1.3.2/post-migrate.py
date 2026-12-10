from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    view = env.ref('dvz_payroll_payslip.employee_payslip_form', raise_if_not_found=False)
    if view and view.active:
        view.write({'active': False})

    # Repair only the broken PF rule label; preserve its calculation and code.
    rules = env['hr.salary.rule'].search([('name', 'ilike', 'Provident Fund')])
    for rule in rules:
        label = rule.name or ''
        clean = label.replace('â€”', '-').replace('—', '-').replace('–', '-')
        if clean != label:
            rule.write({'name': clean})
