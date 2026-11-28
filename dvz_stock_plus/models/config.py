from odoo import fields, models

PREFIX = 'dvz_stock_plus.'


def is_enabled(env, key, default=False):
    value = env['ir.config_parameter'].sudo().get_param(PREFIX + key)
    return (value == 'True') if value is not None else default


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dvz_plus_auto_project = fields.Boolean(
        string='Auto-link projects from Sales Orders',
        config_parameter=PREFIX + 'auto_project', default=True)
    dvz_plus_availability = fields.Boolean(
        string='Show live warehouse availability',
        config_parameter=PREFIX + 'availability', default=True)
    dvz_plus_audit = fields.Boolean(
        string='Enable allocation audit snapshots',
        config_parameter=PREFIX + 'audit', default=True)
    dvz_plus_excel = fields.Boolean(
        string='Enable Excel report exports',
        config_parameter=PREFIX + 'excel', default=True)
    dvz_plus_bulk = fields.Boolean(
        string='Enable bulk stock allocation actions',
        config_parameter=PREFIX + 'bulk', default=True)
    dvz_plus_approval = fields.Boolean(
        string='Require review before partial release',
        config_parameter=PREFIX + 'approval', default=False)
    dvz_plus_dashboard = fields.Boolean(
        string='Enable allocation overview dashboard',
        config_parameter=PREFIX + 'dashboard', default=True)
