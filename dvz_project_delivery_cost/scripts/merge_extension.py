"""Run via --pre-upgrade-scripts before upgrading the merged base addon. Requires upgrade-util."""
def migrate(cr, version):
    cr.execute("SELECT state FROM ir_module_module WHERE name=%s", ('dvz_project_delivery_cost_extension',))
    row = cr.fetchone()
    if not row or row[0] not in ('installed', 'to upgrade', 'to remove'):
        return
    from odoo.upgrade import util
    # Preserve source metadata and records rather than uninstalling the extension.
    util.merge_module(cr, 'dvz_project_delivery_cost_extension', 'dvz_project_delivery_cost', update_dependers=True)
