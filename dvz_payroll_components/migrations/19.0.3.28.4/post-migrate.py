"""Preserve the existing Payroll notebook when module XML reloads."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    integrated = env.ref('dvz_payroll_components.view_dvz_payroll_integrated_tabs',
                         raise_if_not_found=False)
    standalone = env.ref('dvz_payroll_components.view_dvz_employee_salary_form',
                         raise_if_not_found=False)
    # The standalone XML view is reactivated on upgrade; do not allow a
    # duplicated Benefits & Probation page beside an active integrated view.
    if integrated and integrated.active and standalone and standalone.active:
        standalone.write({'active': False})
