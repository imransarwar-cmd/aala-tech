"""Consolidate custom payroll menus under the existing native Payroll app."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Retain XML IDs and historic payroll data; hide only duplicate custom menus.
    for xmlid in ('menu_dvz_payroll_root', 'menu_dvz_components', 'menu_dvz_tax_years', 'menu_dvz_assignments'):
        menu = env.ref('dvz_payroll_components.' + xmlid, raise_if_not_found=False)
        if menu and menu._name == 'ir.ui.menu' and menu.exists():
            menu.write({'active': False})
    # These are the visible links under the native Odoo Payroll application.
    for xmlid in ('menu_dvz_components_under_hr', 'menu_dvz_tax_under_hr'):
        menu = env.ref('dvz_payroll_components.' + xmlid, raise_if_not_found=False)
        if menu and menu._name == 'ir.ui.menu' and menu.exists():
            parent = env.ref('om_hr_payroll.menu_hr_payroll_root', raise_if_not_found=False)
            if parent:
                menu.write({'active': True, 'parent_id': parent.id})
