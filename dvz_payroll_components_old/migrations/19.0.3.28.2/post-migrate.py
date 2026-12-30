"""Update only FBR tab visibility in the existing generated employee view."""
from lxml import etree
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    view = env.ref('dvz_payroll_components.view_dvz_payroll_integrated_tabs',
                   raise_if_not_found=False)
    if not view or not view.active:
        return  # The updated XML fallback already contains the condition.
    root = etree.fromstring(view.with_context(lang='en_US').arch_db.encode())
    pages = root.xpath("//page[@name='dvz_payroll_fbr_page']")
    if not pages:
        return
    condition = "dvz_nationality_code != 'PK'"
    for page in pages:
        old = page.get('invisible')
        if not old:
            page.set('invisible', condition)
        elif condition not in old:
            page.set('invisible', f'({old}) or ({condition})')
        if not page.xpath("./field[@name='dvz_nationality_code']"):
            page.insert(0, etree.Element('field', name='dvz_nationality_code', invisible='1'))
    view.with_context(lang='en_US').write({'arch_db': etree.tostring(root, encoding='unicode')})
    # The module XML reload can reactivate the older standalone layout.
    # Preserve the already-active integrated layout, without rebuilding it.
    standalone = env.ref('dvz_payroll_components.view_dvz_employee_salary_form',
                         raise_if_not_found=False)
    if standalone and standalone.active:
        standalone.write({'active': False})
