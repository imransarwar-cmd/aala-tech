"""Run inside Odoo shell on the DEVELOPMENT database AFTER module upgrade.

    exec(open('/path/to/dvz_payroll_components/tools/disable_legacy_payslip_tabs.py').read())

Affects only obsolete, module-owned views that injected legacy extra tabs.
Never deletes payslip records, native inputs, or salary rules.
"""
from odoo import SUPERUSER_ID

TAG_NAMES = ('dvz_monthly_components', 'dvz_worked_days', 'dvz_fbr_tax')
refs = env['ir.model.data'].sudo().search([
    ('module', '=', 'dvz_payroll_components'),
    ('model', '=', 'ir.ui.view'),
])
views = env['ir.ui.view'].sudo().browse(refs.mapped('res_id')).exists()
legacy = views.filtered(
    lambda view: view.model == 'hr.payslip'
    and any(tag in (view.arch_db or '') for tag in TAG_NAMES)
)
for view in legacy:
    print('Disabling legacy payslip tab view:', view.id, view.name)
    view.write({'active': False})
print('Legacy views disabled:', len(legacy))
# Odoo shell transactions are not committed automatically in all configurations.
env.cr.commit()
