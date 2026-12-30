from odoo import api, SUPERUSER_ID
from odoo.addons.dvz_payroll_components.hooks import hide_legacy_menus


def migrate(cr, version):
    hide_legacy_menus(api.Environment(cr, SUPERUSER_ID, {}))
