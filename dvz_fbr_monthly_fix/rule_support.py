"""Scoped DVZ_FBR salary-rule repair. No employee form or addon modification."""
from odoo.exceptions import UserError
from odoo import _

# om_hr_payroll safe_eval receives payslip as a BrowsableObject. The true
# hr.payslip record is payslip.dict, unlike payslip.dvz_tax_amount.
FBR_RULE_PYTHON = """result = 0.0
for fbr_input in payslip.dict.input_line_ids:
    if fbr_input.code == 'DVZ_FBR':
        if not fbr_input.version_id or fbr_input.version_id.id == contract.id:
            result -= fbr_input.amount or 0.0
"""
LEGACY_EXPRESSIONS = {
    'result = -payslip.dvz_tax_amount',
    'result = -payslip.dict.dvz_tax_amount',
}


def configure_fbr_rule(env, structure):
    """Create or fix just DVZ_FBR on a specific existing salary structure.

    Never modify unrelated salary rules or custom DVZ_FBR formulas. Return the
    rule for use by native Compute Sheet. Transaction is owned by Odoo.
    """
    existing = structure.rule_ids.filtered(lambda r: r.code == 'DVZ_FBR')
    if len(existing) > 1:
        raise UserError(_('More than one DVZ_FBR rule exists on structure %s.') % structure.name)
    if existing:
        rule = existing[0]
        formula = (rule.amount_python_compute or '').strip()
        if formula == FBR_RULE_PYTHON.strip():
            return rule
        if formula not in LEGACY_EXPRESSIONS:
            raise UserError(_('Structure %s has a custom DVZ_FBR rule; review its formula manually. No changes were made.') % structure.name)
        rule.write({'amount_select': 'code', 'amount_python_compute': FBR_RULE_PYTHON,
                    'appears_on_payslip': True, 'condition_select': 'none'})
        return rule

    rules = structure.rule_ids
    gross = rules.filtered(lambda r: r.code == 'GROSS')
    net = rules.filtered(lambda r: r.code == 'NET')
    basic = rules.filtered(lambda r: r.code == 'BASIC')
    if not gross or not net or not basic:
        raise UserError(_('Structure %s needs native BASIC, GROSS and NET rules before FBR can be linked.') % structure.name)
    first_gross = min(gross.mapped('sequence'))
    first_net = min(net.mapped('sequence'))
    if first_net - first_gross < 2:
        raise UserError(_('Structure %s has no available rule sequence between GROSS and NET.') % structure.name)
    seq = first_gross + (first_net - first_gross) // 2
    category = env['hr.salary.rule.category'].search([('code', '=', 'DED')], limit=1)
    if not category:
        raise UserError(_('Missing standard DED salary rule category.'))
    new_rule = env['hr.salary.rule'].create({
        'name': 'Pakistan FBR Income Tax', 'code': 'DVZ_FBR',
        'sequence': seq, 'category_id': category.id,
        'condition_select': 'none', 'amount_select': 'code',
        'amount_python_compute': FBR_RULE_PYTHON,
        'appears_on_payslip': True,
    })
    structure.write({'rule_ids': [(4, new_rule.id)]})
    return new_rule
