"""Payroll cut-off dates: the 26th through the following 25th.

These are defaults only; users can edit dates. Never rewrite saved payslips.
"""
from datetime import date
from odoo import api, fields, models


def cutoff_period(today):
    """Return inclusive (start, end) for the period containing today.

    A payroll cycle ends on the 25th. On the 26th the next cycle starts.
    """
    today = fields.Date.to_date(today)
    if today.day <= 25:
        end = today.replace(day=25)
        if today.month == 1:
            start = date(today.year - 1, 12, 26)
        else:
            start = date(today.year, today.month - 1, 26)
    else:
        start = today.replace(day=26)
        if today.month == 12:
            end = date(today.year + 1, 1, 25)
        else:
            end = date(today.year, today.month + 1, 25)
    return start, end


def period_ending_on_25(date_to):
    """Given a selected 25th, derive the corresponding 26th start."""
    end = fields.Date.to_date(date_to)
    if end.day != 25:
        return None
    if end.month == 1:
        return date(end.year - 1, 12, 26)
    return date(end.year, end.month - 1, 26)


class PayslipCutoffDefaults(models.Model):
    _inherit = 'hr.payslip'

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        ctx = self.env.context
        # If a caller deliberately specifies dates (batch, wizard or imports),
        # do not alter them. Treat each date independently.
        start, end = cutoff_period(fields.Date.context_today(self))
        if 'date_from' in fields_list and 'default_date_from' not in ctx:
            result['date_from'] = start
        if 'date_to' in fields_list and 'default_date_to' not in ctx:
            result['date_to'] = end
        return result


class PayslipBatchCutoffDefaults(models.Model):
    _inherit = 'hr.payslip.run'

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        ctx = self.env.context
        start, end = cutoff_period(fields.Date.context_today(self))
        if 'date_start' in fields_list and 'default_date_start' not in ctx:
            result['date_start'] = start
        if 'date_end' in fields_list and 'default_date_end' not in ctx:
            result['date_end'] = end
        return result
