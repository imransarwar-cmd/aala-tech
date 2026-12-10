"""Refresh nationality-based expected payroll currency after module upgrade."""
from odoo import api, SUPERUSER_ID

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    employees = env['hr.employee'].with_context(active_test=False).search([])
    # Computed, non-stored fields are evaluated on demand; invalidate cache only.
    employees.invalidate_recordset(['dvz_payroll_currency_id', 'dvz_payroll_currency_warning'])
