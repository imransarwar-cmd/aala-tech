"""Refresh the existing Payroll nested tab layout with monthly FBR previews."""
from odoo import api, SUPERUSER_ID
from odoo.addons.dvz_payroll_components.tools.merge_employee_payroll_tabs import configure_employee_tabs

def migrate(cr, version):
    configure_employee_tabs(api.Environment(cr, SUPERUSER_ID, {}))
