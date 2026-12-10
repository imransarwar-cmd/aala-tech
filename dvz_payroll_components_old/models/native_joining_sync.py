"""Keep probation dates aligned with the native Odoo contract start date."""
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models

class NativeJoiningProbationSync(models.Model):
    _inherit = 'hr.version'

    def _dvz_sync_probation_on_contract_start(self):
        if self.env.context.get('dvz_probation_sync'):
            return
        for version in self:
            employee = version.employee_id
            if not employee or not version.contract_date_start:
                continue
            # A salary revision may create a new employment version; don't
            # replace original probation dates for already-established staff.
            if employee.dvz_probation_status == 'confirmed':
                continue
            start = version.contract_date_start
            if employee.dvz_probation_start and employee.dvz_probation_start != start:
                # Only synchronize if this is the employee's earliest contract.
                earlier = self.search([('employee_id', '=', employee.id),
                    ('id', '!=', version.id), ('contract_date_start', '<', start)], limit=1)
                if earlier:
                    continue
            months = employee.dvz_probation_months or 3
            values = {'dvz_probation_start': start,
                      'dvz_probation_end': start + relativedelta(months=months, days=-1)}
            if employee.dvz_probation_status == 'not_started':
                values['dvz_probation_status'] = 'probation'
            employee.with_context(dvz_probation_sync=True).write(values)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if any('contract_date_start' in vals for vals in vals_list):
            records._dvz_sync_probation_on_contract_start()
        return records

    def write(self, vals):
        result = super().write(vals)
        if 'contract_date_start' in vals:
            self._dvz_sync_probation_on_contract_start()
        return result
