"""Add the fixed-tax controls to the existing integrated FBR page only.

The previously generated view is noupdate and is not replaced by normal XML
loading. Do not reconstruct the employee Payroll notebook or modify other tabs.
"""
from lxml import etree
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    view = env.ref('dvz_payroll_components.view_dvz_payroll_integrated_tabs',
                   raise_if_not_found=False)
    if not view or not view.active:
        return  # The regular XML fallback has the fields already.
    view = view.with_context(lang='en_US')
    root = etree.fromstring(view.arch_db.encode())
    pages = root.xpath("//page[@name='dvz_payroll_fbr_page']")
    if len(pages) != 1:
        raise ValueError('Cannot safely update the existing FBR Tax page: expected exactly one page.')
    page = pages[0]
    method = page.xpath(".//field[@name='dvz_fbr_tax_method']")
    amount = page.xpath(".//field[@name='dvz_fbr_fixed_monthly_tax']")
    if not method and not amount:
        group = etree.Element('group', string='FBR Tax Deduction')
        etree.SubElement(group, 'field', name='dvz_fbr_tax_method')
        etree.SubElement(group, 'field', name='dvz_fbr_fixed_monthly_tax',
                         invisible="dvz_fbr_tax_method != 'fixed'",
                         required="dvz_fbr_tax_method == 'fixed'")
        # Keep existing fields, groups, visibility and sub-tab order intact.
        first_group = page.find('group')
        page.insert(page.index(first_group) if first_group is not None else len(page), group)
        view.write({'arch_db': etree.tostring(root, encoding='unicode')})
    elif len(method) != 1 or len(amount) != 1:
        raise ValueError('Existing FBR fixed-tax controls are incomplete or duplicated.')
    # XML reload may reactivate the standalone fallback. Preserve current layout.
    standalone = env.ref('dvz_payroll_components.view_dvz_employee_salary_form',
                         raise_if_not_found=False)
    if standalone and standalone.active:
        standalone.write({'active': False})
