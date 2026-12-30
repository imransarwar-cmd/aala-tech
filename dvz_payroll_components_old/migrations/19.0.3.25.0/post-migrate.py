"""Consolidate custom Payroll menu links without changing salary data or views."""
from odoo import api, SUPERUSER_ID

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    root = env.ref("om_hr_payroll.menu_hr_payroll_root", raise_if_not_found=False)
    group = env.ref("dvz_payroll_components.menu_dvz_payroll_tools", raise_if_not_found=False)
    if not root or not group:
        return
    group.write({"parent_id": root.id, "active": True})
    for xmlid in ("menu_dvz_runs", "menu_dvz_components", "menu_dvz_tax_years"):
        menu = env.ref("dvz_payroll_components." + xmlid, raise_if_not_found=False)
        if menu and menu.exists():
            menu.write({"parent_id": group.id, "active": True})
    for xmlid in ("menu_dvz_tax_under_hr", "menu_dvz_components_under_hr",
                  "menu_dvz_payroll_root", "menu_dvz_assignments"):
        menu = env.ref("dvz_payroll_components." + xmlid, raise_if_not_found=False)
        if menu and menu.exists():
            menu.write({"active": False})
