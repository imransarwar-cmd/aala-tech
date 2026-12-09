"""Edition-aware Payroll tab organizer.

Keep the entire original native Payroll view inside an Odoo Contract subtab.
No native fields are deleted, no accounting/salary rules altered. Fallback
standalone Payroll Setup page remains if the edition has no unique native page.
"""
import copy
import logging
from lxml import etree

_logger = logging.getLogger(__name__)


def _page_locator(page):
    name = page.get('name')
    if name:
        if "'" not in name:
            return "//sheet/notebook/page[@name='%s']" % name
        return '//sheet/notebook/page[@name="%s"]' % name
    peers = [p for p in page.getparent() if p.tag == 'page']
    return '//sheet/notebook/page[%s]' % (peers.index(page) + 1)


def make_merge_arch(existing_arch, combined_arch):
    """Return edition-specific view inheritance + optional old Payslip tab hide."""
    existing = etree.fromstring(existing_arch.encode() if isinstance(existing_arch, str) else existing_arch)
    combined = etree.fromstring(combined_arch.encode() if isinstance(combined_arch, str) else combined_arch)
    source = existing.xpath('.//page[@name="dvz_employee_salary_components"]')
    target = [p for p in combined.xpath('//sheet/notebook/page')
              if (p.get('string') or '').strip().casefold() == 'payroll']
    if len(source) != 1 or len(target) != 1:
        raise ValueError('Payroll or source Payroll Setup page not uniquely identifiable')

    base_page = target[0]
    locator = _page_locator(base_page)
    source_tabs = source[0].xpath('./notebook[@name="dvz_payroll_organized_notebook"]')
    if len(source_tabs) != 1:
        raise ValueError('Organized Payroll notebook not in fallback view')

    # Preserve the edition's real contract overview, wage, salary structure,
    # and anything else supplied by native Payroll extensions.
    previous = base_page.xpath('./notebook[@name="dvz_payroll_organized_notebook"]/page[@name="dvz_native_contract_page"]')
    native_children = (list(previous[0]) if len(previous) == 1 else
                       [x for x in base_page if x.get('name') != 'dvz_payroll_organized_notebook'
                        and x.get('name') != 'dvz_is_pk_payroll'])
    replacement = etree.Element('page', **base_page.attrib)
    etree.SubElement(replacement, 'field', name='dvz_is_pk_payroll', invisible='1')
    tabs = etree.SubElement(replacement, 'notebook', name='dvz_payroll_organized_notebook')
    order = ['dvz_salary_probation_page', 'dvz_salary_reviews_page', 'dvz_allowances_page',
             'dvz_fbr_tax_page', 'dvz_deductions_page']
    for tabname in order:
        pages = source_tabs[0].xpath('./page[@name="%s"]' % tabname)
        if len(pages) != 1:
            raise ValueError('Missing custom payroll tab %s' % tabname)
        newpage = copy.deepcopy(pages[0])
        # Computed helper must be loaded in parent before page invisibility.
        if tabname == 'dvz_fbr_tax_page':
            for helper in newpage.xpath('./field[@name="dvz_is_pk_payroll"]'):
                newpage.remove(helper)
        tabs.append(newpage)

    contract = etree.SubElement(tabs, 'page', name='dvz_native_contract_page', string='Odoo Contract')
    for node in native_children:
        contract.append(copy.deepcopy(node))

    history = source_tabs[0].xpath('./page[@name="dvz_salary_history_page"]')
    if len(history) != 1:
        raise ValueError('Missing salary history tab')
    tabs.append(copy.deepcopy(history[0]))

    xpath = etree.Element('xpath', expr=locator, position='replace')
    xpath.append(replacement)
    detail_pages = [p for p in combined.xpath('//sheet/notebook/page')
                    if (p.get('string') or '').strip().casefold() == 'payslip details']
    hide = None
    if len(detail_pages) == 1:
        hide_node = etree.Element('xpath', expr=_page_locator(detail_pages[0]), position='attributes')
        etree.SubElement(hide_node, 'attribute', name='invisible').text = '1'
        hide = etree.tostring(hide_node, encoding='unicode')
    return etree.tostring(xpath, encoding='unicode'), hide


def configure_employee_tabs(env):
    extension = env.ref('dvz_payroll_components.view_dvz_employee_salary_form', raise_if_not_found=False)
    base = env.ref('hr.view_employee_form', raise_if_not_found=False)
    if not extension or not base:
        return False
    # The module's source XML is restored on upgrade before this helper runs.
    # When an older dynamically merged view still exists, use our stable
    # fallback source instead of relying on its obsolete embedded markup.
    from .employee_benefits_source import ORIGINAL_BENEFITS_ARCH
    try:
        combined = env['hr.employee'].with_context(lang='en_US').get_view(view_id=base.id, view_type='form')
        merge, hide = make_merge_arch(ORIGINAL_BENEFITS_ARCH, combined['arch'])
    except Exception as exc:
        _logger.warning('Keeping fallback Payroll Setup: native Payroll cannot be organized: %s', exc)
        try:
            with env.cr.savepoint():
                extension.write({'arch_db': ORIGINAL_BENEFITS_ARCH, 'active': True})
        except Exception:
            _logger.exception('Could not restore fallback view')
        return False
    try:
        with env.cr.savepoint():
            extension.write({'priority': 9000, 'active': True, 'arch_db': '<data>%s</data>' % merge})
    except Exception as exc:
        _logger.warning('Dynamic Payroll tab view failed; keeping fallback view: %s', exc)
        with env.cr.savepoint():
            extension.write({'arch_db': ORIGINAL_BENEFITS_ARCH, 'active': True})
        return False
    if hide:
        record = env.ref('dvz_payroll_components.view_hide_employee_payslip_details_tab', raise_if_not_found=False)
        vals = dict(name='dvz.hr.employee.hide.payslip.details', type='form', model='hr.employee',
                    inherit_id=base.id, mode='extension', priority=9100,
                    arch_db='<data>%s</data>' % hide, active=True)
        try:
            with env.cr.savepoint():
                if record:
                    record.write(vals)
                else:
                    created = env['ir.ui.view'].create(vals)
                    env['ir.model.data'].create(dict(module='dvz_payroll_components',
                        name='view_hide_employee_payslip_details_tab', model='ir.ui.view',
                        res_id=created.id, noupdate=True))
        except Exception as exc:
            _logger.warning('Payroll organized but cannot hide legacy Payslip Details: %s', exc)
    _logger.info('Employee Payroll organized into salary, reviews, allowances, FBR, deductions, contract and history')
    return True
