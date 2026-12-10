"""Default 26th–25th payroll windows for manual payslips and pay runs.

Only supplies defaults for newly created records. Explicit dates from a batch,
API, action context, or manual edits are never replaced.
"""
from datetime import date
from calendar import monthrange
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models


def period_26_to_25(today):
    """Current payroll window containing today; inclusive boundaries."""
    anchor = today.replace(day=26)
    if today.day < 26:
        anchor -= relativedelta(months=1)
    ending = anchor + relativedelta(months=1) - relativedelta(days=1)
    return anchor, ending


def _fill_period_defaults(record, field_names, start_key, end_key, defaults):
    """Respect explicit Odoo action context/default values (including pay runs)."""
    context = record.env.context
    if context.get('default_' + start_key) is not None or context.get('default_' + end_key) is not None:
        return defaults
    if context.get('default_payslip_run_id') or context.get('default_payslip_run_ids'):
        return defaults
    if start_key in defaults or end_key in defaults:
        # Native payroll normally populates standard calendar-month dates.
        # Replace them only when both requested fields are being defaulted.
        if start_key not in field_names or end_key not in field_names:
            return defaults
    today = fields.Date.context_today(record)
    start, end = period_26_to_25(today)
    if start_key in field_names:
        defaults[start_key] = start
    if end_key in field_names:
        defaults[end_key] = end
    return defaults


class HrPayslipPeriodDefaults(models.Model):
    _inherit = 'hr.payslip'

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        return _fill_period_defaults(self, fields_list, 'date_from', 'date_to', vals)


class HrPayslipRunPeriodDefaults(models.Model):
    _inherit = 'hr.payslip.run'

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        return _fill_period_defaults(self, fields_list, 'date_start', 'date_end', vals)


class HrPayslipPeriodOnEmployee(models.Model):
    _inherit = 'hr.payslip'

    @api.onchange('employee_id')
    def _dvz_default_period_after_employee_change(self):
        """Replace the native calendar-month preset on unsaved new payslips.

        Existing records and manually selected non-calendar windows are untouched.
        """
        for slip in self:
            if slip._origin.id or not slip.date_from or not slip.date_to:
                continue
            start, end = slip.date_from, slip.date_to
            if start.year == end.year and start.month == end.month and start.day == 1 and end.day == monthrange(end.year, end.month)[1]:
                slip.date_from = start - relativedelta(months=1) + relativedelta(days=25)
                slip.date_to = start + relativedelta(days=24)
