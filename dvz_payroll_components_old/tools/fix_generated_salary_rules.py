"""Run once inside an Odoo shell against a DEVELOPMENT database.
Usage in Odoo shell:
exec(open('/ABSOLUTE/PATH/dvz_payroll_components/tools/fix_generated_salary_rules.py').read())
"""
import re

# The older extension generated precisely these patterns.
PATTERN = re.compile(
    r"^result = (?P<negative>-?)\(inputs\.get\('(?P<code>DVZ_[A-Z0-9_]+)'\)\.amount "
    r"if inputs\.get\('(?P=code)'\) else 0\.0\)$"
)
Rule = env['hr.salary.rule']
changed = []
skipped = []
for rule in Rule.search([('code', '=like', 'DVZ_%')]):
    expr = (rule.amount_python_compute or '').strip()
    match = PATTERN.fullmatch(expr)
    if not match or match.group('code') != rule.code:
        skipped.append((rule.id, rule.code))
        continue
    code = match.group('code')
    deduction = bool(match.group('negative'))
    new_expr = (
        "result = 0.0\n"
        "for line in payslip.input_line_ids:\n"
        "    if line.code == %r:\n"
        "        result += (line.amount or 0.0)" % code
    )
    if deduction:
        new_expr += "\nresult = -result"
    rule.write({'amount_python_compute': new_expr})
    changed.append((rule.id, code))
print('Fixed generated salary rules:', changed)
print('Other DVZ rules left unchanged:', skipped)
print('Review output, then run env.cr.commit() in this test shell to save.')
