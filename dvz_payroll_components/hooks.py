def hide_legacy_menus(env):
    """Hide obsolete menus only when their external IDs already exist."""
    for name in ('menu_dvz_employee_salary', 'menu_dvz_assignments_under_hr'):
        menu = env.ref('dvz_payroll_components.' + name, raise_if_not_found=False)
        if menu and menu._name == 'ir.ui.menu' and menu.exists():
            menu.write({'active': False})


def post_init_hook(env):
    hide_legacy_menus(env)
    from .tools.merge_employee_payroll_tabs import configure_employee_tabs
    configure_employee_tabs(env)
