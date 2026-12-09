from odoo import api, SUPERUSER_ID


POLICIES = {
    'fuel': 'FUEL', 'accommodation': 'ACCOMMODATION', 'travel': 'TRAVEL',
    'mobile': 'MOBILE', 'meal': 'MEAL', 'special_duty': 'SPECIAL_DUTY',
    'car_maint': 'CAR_MAINT', 'medical': 'MEDICAL', 'air_ticket': 'AIR_TICKET',
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for external, code in POLICIES.items():
        rule = env.ref('dvz_employee_benefits.salary_rule_dvz_' + external, raise_if_not_found=False)
        if not rule:
            continue
        key = 'car_maintenance' if external == 'car_maint' else external
        call = "payslip.dict._eb_allowance_amount(contract, '%s', 'DVZ_%s')" % (key, code)
        rule.write({
            'condition_python': 'result = %s != 0.0' % call,
            'amount_python_compute': 'result = %s' % call,
        })
    structure = env.ref('dvz_employee_benefits.dvz_salary_structure', raise_if_not_found=False)
    adjustment = env.ref('dvz_employee_benefits.salary_rule_basic_proration_adjustment', raise_if_not_found=False)
    if structure and adjustment and adjustment not in structure.rule_ids:
        structure.write({'rule_ids': [(4, adjustment.id)]})
