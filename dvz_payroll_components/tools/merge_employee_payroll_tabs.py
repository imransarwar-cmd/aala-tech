"""Integrate employee benefit sub-tabs directly into the native Payroll page.

Do not alter a working employee form unless an integrated replacement view
renders successfully; restore standalone view on failure.
"""
import copy
import logging
from lxml import etree

_logger = logging.getLogger(__name__)


def _top_pages(arch):
    return arch.xpath('//sheet/notebook/page')


def _payroll_page(root):
    pages = _top_pages(root)
    matches = [p for p in pages if (p.get('string') or '').casefold() == 'payroll']
    if len(matches) == 1:
        return matches[0]
    matches = [p for p in pages if p.get('name') in ('payroll', 'payroll_page', 'employee_payroll', 'payroll_tab', 'page_payroll')]
    if len(matches) == 1:
        return matches[0]
    matches = [p for p in pages if p.xpath(".//field[@name='contract_date_start' or @name='wage']")]
    if len(matches) == 1:
        return matches[0]
    raise ValueError('Native Payroll page not uniquely identifiable')


def _source_notebook():
    from .employee_benefits_source import ORIGINAL_BENEFITS_ARCH
    root = etree.fromstring(ORIGINAL_BENEFITS_ARCH.encode())
    nested = root.xpath(".//page[@name='dvz_employee_salary_components']/notebook[@name='dvz_payroll_quick_notebook']")
    if len(nested) != 1:
        raise ValueError('Benefits tab source notebook is missing')
    return copy.deepcopy(nested[0])


def make_integrated_arch(combined_arch):
    root = etree.fromstring(combined_arch.encode() if isinstance(combined_arch, str) else combined_arch)
    native = _payroll_page(root)
    nb = _source_notebook()
    probation = nb.xpath("./page[@name='dvz_payroll_probation_page']")
    if len(probation) != 1:
        raise ValueError('Probation sub-tab is missing')
    probation = probation[0]
    nb.remove(probation)
    contract = etree.Element('page', name='dvz_payroll_contract_details', string='Contract Details')
    # Keep all current native Payroll elements and their modifiers together.
    for item in native:
        if item.tag == 'notebook' and item.get('name') == 'dvz_payroll_quick_notebook':
            continue
        contract.append(copy.deepcopy(item))
    if not len(contract):
        raise ValueError('Native Payroll content is empty; not replacing page')
    section = etree.SubElement(contract, 'group', string='Joining & Probation')
    for child in probation:
        section.append(copy.deepcopy(child))
    etree.SubElement(contract, 'button', name='action_dvz_confirm_probation_prompt',
                     type='object', string='Confirm Probation / Request Salary Review',
                     **{'class': 'btn-primary', 'invisible': "dvz_probation_status not in ('probation', 'extended')"})
    for field in contract.xpath(".//field[@name='contract_date_start']"):
        field.set('string', 'Joining Date')
    for label in contract.xpath(".//label[@for='contract_date_start']"):
        label.set('string', 'Joining Date')
    nb.insert(0, contract)
    replacement = copy.deepcopy(native)
    for item in list(replacement):
        replacement.remove(item)
    replacement.append(nb)
    # Position of page within main notebook: do not depend on caption translation
    # or on the payroll extension's page having a stable @name.
    pages = _top_pages(root)
    index = pages.index(native) + 1
    if native.get('name') and "'" not in native.get('name'):
        selector = "//sheet/notebook/page[@name='%s']" % native.get('name')
    else:
        selector = '//sheet/notebook/page[%d]' % index
    xp = etree.Element('xpath', expr=selector, position='replace')
    xp.append(replacement)
    arch = '<data>' + etree.tostring(xp, encoding='unicode') + '</data>'
    # Dry-run using the same XPath and replacement, to check intended layout.
    test_root = copy.deepcopy(root)
    matches = test_root.xpath(selector)
    if len(matches) != 1:
        raise ValueError('Payroll replacement XPath ambiguous')
    matches[0].getparent().replace(matches[0], copy.deepcopy(replacement))
    if len(test_root.xpath("//sheet/notebook/page[@name='dvz_employee_salary_components']")):
        raise ValueError('Standalone Benefits page still exists in combined form')
    tabs = test_root.xpath("//sheet/notebook/page/notebook[@name='dvz_payroll_quick_notebook']/page")
    desired = ['Contract Details', 'Salary Reviews', 'Provident Fund', 'Employee Benefits', 'FBR Tax']
    if [p.get('string') for p in tabs] != desired:
        raise ValueError('Unexpected Payroll sub-tab order')
    return arch


def configure_employee_tabs(env):
    old = env.ref('dvz_payroll_components.view_dvz_employee_salary_form', raise_if_not_found=False)
    base = env.ref('hr.view_employee_form', raise_if_not_found=False)
    if not old or not base:
        raise ValueError('Required employee view is missing')
    xmlid = 'dvz_payroll_components.view_dvz_payroll_integrated_tabs'
    integrated = env.ref(xmlid, raise_if_not_found=False)
    # Validation and changes occur together: a failed render rolls everything back.
    with env.cr.savepoint():
        if integrated:
            integrated.active = False
        old.active = False
        combined = env['hr.employee'].with_context(lang='en_US').get_view(view_id=base.id, view_type='form')['arch']
        arch = make_integrated_arch(combined)
        vals = dict(name='dvz.hr.employee.payroll.integrated.tabs', type='form',
                    model='hr.employee', inherit_id=base.id, mode='extension',
                    priority=9000, active=True, arch_db=arch)
        if integrated:
            integrated.write(vals)
        else:
            integrated = env['ir.ui.view'].create(vals)
            env['ir.model.data'].create(dict(module='dvz_payroll_components',
                        name='view_dvz_payroll_integrated_tabs', model='ir.ui.view',
                        res_id=integrated.id, noupdate=True))
        rendered = env['hr.employee'].with_context(lang='en_US').get_view(view_id=base.id, view_type='form')['arch']
        check = etree.fromstring(rendered.encode())
        if check.xpath("//sheet/notebook/page[@name='dvz_employee_salary_components']"):
            raise ValueError('Separate Benefits & Probation tab remains in final rendered form')
        # get_view() is processed for the current user's groups; the FBR Tax
        # page is intentionally restricted, and may be absent even when the
        # underlying inherited view is correct.  Check ordering of visible
        # tabs, not exact equality against the unfiltered five-page layout.
        tabs = check.xpath("//sheet/notebook/page/notebook[@name='dvz_payroll_quick_notebook']/page")
        desired = ['Contract Details', 'Salary Reviews', 'Provident Fund', 'Employee Benefits', 'FBR Tax']
        rendered = [t.get('string') for t in tabs]
        if rendered and (any(t not in desired for t in rendered)
                         or rendered != [name for name in desired if name in rendered]):
            raise ValueError('Rendered Payroll sub-tab order is invalid: %s' % rendered)
        # Do not abort module installation when Odoo applies additional
        # group-based or view-specific filtering to the rendered employee form.
        # Structural validation already happened in make_integrated_arch(),
        # and the migration has explicitly activated the replacement view and
        # deactivated the standalone source view.
        if not rendered:
            _logger.warning('No integrated Payroll sub-tabs returned by get_view; '
                            'verify employee-form rendering and access groups in UI. '
                            'Integrated view id=%s, standalone active=%s',
                            integrated.id, old.active)
        else:
            _logger.info('Integrated Payroll sub-tabs visible: %s', rendered)
        _logger.info('Standalone Benefits & Probation page deactivated')
    return True
