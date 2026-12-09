"""Re-home the existing employee benefit fields in Odoo's actual Payroll page.

The native employee Payroll page is supplied by the installed payroll edition,
not by the base hr employee form. Its XML name varies across editions. Resolve
it from the combined form at installation/upgrade time instead of assuming an
unverified XPath or replacing native Payroll fields.
"""
import copy
import logging
from lxml import etree

_logger = logging.getLogger(__name__)


def _page_locator(page, root):
    name = page.get('name')
    if name:
        # Avoid a dependency on translated page captions.
        escaped = name.replace("'", "&apos;")
        if "'" not in name:
            return "//sheet/notebook/page[@name='%s']" % escaped
        return '//sheet/notebook/page[@name="%s"]' % name.replace('"', '&quot;')
    # Fallback is based on the live combined view's direct notebook page order.
    notebook = page.getparent()
    peers = [p for p in notebook if p.tag == 'page']
    return '//sheet/notebook/page[%s]' % (peers.index(page) + 1)


def _pages(root, caption):
    return [p for p in root.xpath('//sheet/notebook/page')
            if (p.get('string') or '').strip().casefold() == caption.casefold()]


def make_merge_arch(existing_arch, combined_arch):
    """Produce a standalone inherited-view arch and optional detail-tab XPath.

    Pure function, allowing static checks without Odoo running. Raises when the
    destination cannot be identified; caller preserves the original tab then.
    """
    original = etree.fromstring(existing_arch.encode() if isinstance(existing_arch, str) else existing_arch)
    combined = etree.fromstring(combined_arch.encode() if isinstance(combined_arch, str) else combined_arch)
    source = original.xpath(".//page[@name='dvz_employee_salary_components']")
    target = _pages(combined, 'Payroll')
    if len(source) != 1 or len(target) != 1:
        raise ValueError('Payroll or custom Benefits & Probation page not uniquely identifiable')
    payroll_xpath = _page_locator(target[0], combined)
    source_page = source[0]
    content = etree.Element('group', name='dvz_employee_payroll_details', col='2',
                            groups=source_page.get('groups', 'hr.group_hr_user'))
    for child in list(source_page):
        content.append(copy.deepcopy(child))
    # A full-width section prevents Odoo from squashing the employee benefit list.
    outer = etree.Element('group', col='1', name='dvz_employee_payroll_section')
    outer.append(content)
    xpath = etree.Element('xpath', expr=payroll_xpath, position='inside')
    xpath.append(outer)
    # Also insert a copy of the Salary Reviews nested tab BEFORE the first
    # native Payroll page element, keeping approvals visible without scrolling.
    reviews = original.xpath(".//page[@name='dvz_employee_salary_components']/notebook[@name='dvz_payroll_quick_notebook']")
    if len(reviews) == 1 and len(target[0]):
        first_child = etree.Element('xpath', expr=payroll_xpath + '/*[1]', position='before')
        first_child.append(copy.deepcopy(reviews[0]))
        # Don't insert the same notebook again inside the rest of custom fields.
        for old in content.xpath("./notebook[@name='dvz_payroll_quick_notebook']"):
            content.remove(old)
        merge_arch = etree.tostring(first_child, encoding='unicode') + etree.tostring(xpath, encoding='unicode')
    else:
        merge_arch = etree.tostring(xpath, encoding='unicode')
    details = _pages(combined, 'Payslip Details')
    hide_arch = None
    if len(details) == 1:
        hide = etree.Element('xpath', expr=_page_locator(details[0], combined), position='attributes')
        etree.SubElement(hide, 'attribute', name='invisible').text = '1'
        hide_arch = etree.tostring(hide, encoding='unicode')
    return merge_arch, hide_arch


def configure_employee_tabs(env):
    """Safe, idempotent post-install/upgrade view update; retains all field data."""
    extension = env.ref('dvz_payroll_components.view_dvz_employee_salary_form', raise_if_not_found=False)
    base = env.ref('hr.view_employee_form', raise_if_not_found=False)
    if not extension or not base:
        _logger.warning('Employee view not available for Payroll tab merge')
        return False
    # Temporarily return to the original source view after a previous merge, so
    # re-upgrades can rediscover the currently installed native Payroll page.
    current = etree.fromstring(extension.arch_db.encode())
    if current.xpath(".//page[@name='dvz_employee_salary_components']"):
        original = extension.arch_db
    else:
        from .employee_benefits_source import ORIGINAL_BENEFITS_ARCH
        original = ORIGINAL_BENEFITS_ARCH
    try:
        form = env['hr.employee'].with_context(lang='en_US').get_view(view_id=base.id, view_type='form')
        merge, hide = make_merge_arch(original, form['arch'])
    except (ValueError, etree.XMLSyntaxError, KeyError) as exc:
        _logger.warning('Keeping existing Benefits tab: cannot safely identify native Payroll page: %s', exc)
        return False
    # The native payroll page may be introduced by a sibling extension view.
    # Assign a late priority so the target page exists when this view is applied.
    # Failed dynamic view inheritance must never prevent upgrade or erase the
    # editable Benefits tab. Roll back only this optional UI modification.
    try:
        with env.cr.savepoint():
            extension.write({'priority': 9000, 'active': True, 'arch_db': '<data>%s</data>' % merge})
    except Exception as exc:
        _logger.warning('Could not insert employee benefits into Payroll; existing tab retained: %s', exc)
        return False
    if hide:
        record = env.ref('dvz_payroll_components.view_hide_employee_payslip_details_tab', raise_if_not_found=False)
        vals = dict(name='dvz.hr.employee.hide.payslip.details', type='form', model='hr.employee',
                    inherit_id=base.id, mode='extension', priority=950,
                    arch_db='<data>%s</data>' % hide, active=True)
        vals['priority'] = 9100
        try:
            with env.cr.savepoint():
                if record:
                    record.write(vals)
                else:
                    record = env['ir.ui.view'].create(vals)
                    env['ir.model.data'].create(dict(module='dvz_payroll_components',
                                 name='view_hide_employee_payslip_details_tab', model='ir.ui.view',
                                 res_id=record.id, noupdate=True))
        except Exception as exc:
            _logger.warning('Merged benefits; Payslip Details could not be hidden: %s', exc)
    _logger.info('Employee benefits and probation fields moved into native Payroll tab')
    return True
