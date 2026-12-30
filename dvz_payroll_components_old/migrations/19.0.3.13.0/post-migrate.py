"""Place native Odoo Payroll content in the final Contract Details sub-tab."""
from odoo import api, SUPERUSER_ID
from odoo.addons.dvz_payroll_components.tools.merge_employee_payroll_tabs import configure_employee_tabs

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    configure_employee_tabs(env)
