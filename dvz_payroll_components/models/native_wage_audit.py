"""Audit changes made through Odoo native Employment Versions.

Automatic changes approved through our Salary Review are deliberately excluded,
so that a single approved increment generates only one history entry.
"""
from odoo import api, fields, models, _


class NativeVersionSalaryAudit(models.Model):
    _inherit = 'hr.version'

    def _dvz_audit_native_change(self, old_wage_by_id):
        if self.env.context.get('dvz_salary_review_version') or self.env.context.get('dvz_skip_native_salary_audit'):
            return
        Review = self.env['dvz.employee.salary.review'].sudo()
        for version in self:
            employee = version.employee_id
            if not employee or not employee.exists() or not version.wage or version.wage <= 0:
                continue
            old = old_wage_by_id.get(version.id)
            if old is not None and abs(float(old) - version.wage) < 0.005:
                continue
            if old is None:
                previous = self.search([('employee_id', '=', employee.id),
                                        ('id', '!=', version.id),
                                        ('date_version', '<', version.date_version)],
                                       order='date_version desc', limit=1)
                old = previous.wage if previous else 0.0
            if old is None or abs(float(old) - version.wage) < 0.005:
                continue
            # If a review already references this version, it is the approved source.
            approved = Review.search([('employment_version_id', '=', version.id),
                                      ('review_type', 'in', ['probation', 'annual', 'promotion'])], limit=1)
            if approved:
                continue
            # Repeated manual modifications to an existing native version are
            # independently auditable. Only skip an identical latest value.
            latest = Review.search([('employment_version_id', '=', version.id),
                                    ('review_type', 'in', ['joining', 'revision'])],
                                   order='id desc', limit=1)
            if latest and abs(latest.proposed_wage - version.wage) < 0.005:
                continue
            Review.with_context(dvz_review_workflow=True).create({
                'employee_id': employee.id,
                'review_type': 'joining' if not old else 'revision',
                'current_wage': old,
                'proposed_wage': version.wage,
                'effective_date': version.date_version or fields.Date.today(),
                'reason': _('Recorded automatically from a native Employment Version wage change.'),
                'state': 'applied',
                'employment_version_id': version.id,
                'applied_on': fields.Datetime.now(),
            })

    @api.model_create_multi
    def create(self, vals_list):
        result = super().create(vals_list)
        result._dvz_audit_native_change({})
        return result

    def write(self, vals):
        old = {r.id: r.wage for r in self} if 'wage' in vals else {}
        result = super().write(vals)
        if old:
            self._dvz_audit_native_change(old)
        return result
