"""Remove only old zero-value custom input placeholders from draft slips.

Never touch finalized payslips, positive amounts, or unrelated codes.
"""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    model = env['hr.payslip.input']
    zeros = model.search([
        ('payslip_id.state', '=', 'draft'),
        ('code', '=like', 'DVZ_%'),
        ('amount', '=', 0),
    ])
    zeros.unlink()
