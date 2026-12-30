"""Update merged Payroll tabs and synchronize native contract start safely."""
from odoo import api, SUPERUSER_ID
from odoo.addons.dvz_payroll_components.tools.merge_employee_payroll_tabs import configure_employee_tabs

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    configure_employee_tabs(env)
    # Do not rewrite historical employment dates from the former custom field.
    # Native contract_date_start now drives joining/probation for new changes.
    for menu_name in ('menu_dvz_components', 'menu_dvz_tax_years'):
        menu = env.ref('dvz_payroll_components.' + menu_name, raise_if_not_found=False)
        if menu:
            menu.write({'active': True})
    # Reconcile only dates previously derived from the duplicate custom field.
    # Preserve manually customized probation dates and employment status.
    from dateutil.relativedelta import relativedelta
    for employee in env['hr.employee'].with_context(active_test=False).search([]):
        start = employee.contract_date_start
        legacy = employee.dvz_joining_date
        if not start or not legacy or start == legacy:
            continue
        old_expected = legacy + relativedelta(months=employee.dvz_probation_months or 3, days=-1)
        if employee.dvz_probation_start == legacy and employee.dvz_probation_end == old_expected:
            employee.with_context(dvz_probation_sync=True).write({
                'dvz_probation_start': start,
                'dvz_probation_end': start + relativedelta(months=employee.dvz_probation_months or 3, days=-1),
            })
