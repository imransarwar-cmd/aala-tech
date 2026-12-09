"""Attendance-backed worked days for om_hr_payroll.

Explicit synchronization; no guessed payable days. Tested in staging before live payroll.
"""
from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import fields, models, _
from odoo.exceptions import UserError


class DvzAttendancePayslip(models.Model):
    _inherit = 'hr.payslip'

    dvz_days_synced = fields.Boolean(string='Attendance Verified', default=False, copy=False, readonly=True)
    dvz_attendance_days = fields.Float(string='Present Days', readonly=True, copy=False)
    dvz_annual_days = fields.Float(string='Approved Annual Leave', readonly=True, copy=False)
    dvz_rest_days = fields.Float(string='Unpaid Rest Days', readonly=True, copy=False)
    dvz_absent_days = fields.Float(string='Unpaid Absence Days', readonly=True, copy=False)

    def _dvz_attendance_snapshot(self):
        """Read-only source of truth: check-ins + validated annual leave.

        Raises on ambiguities instead of silently paying a full period.
        """
        self.ensure_one()
        if not self.employee_id or not self.date_from or not self.date_to:
            return None
        slip = self
        employee = self.employee_id
        begin, end = self.date_from, self.date_to
        if end < begin:
            raise UserError(_('Payroll end date precedes start date.'))
        span = (end - begin).days + 1
        if span > 45:
            raise UserError(_('Payroll period is longer than 45 days; review dates.'))
        tzname = (employee.resource_calendar_id.tz if employee.resource_calendar_id else False) or 'Asia/Karachi'
        tz = ZoneInfo(tzname)
        begin_utc = datetime.combine(begin - timedelta(days=1), time.min)
        end_utc = datetime.combine(end + timedelta(days=2), time.min)
        attendance = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('check_in', '<', fields.Datetime.to_string(end_utc)),
            '|', ('check_out', '=', False),
            ('check_out', '>=', fields.Datetime.to_string(begin_utc)),
        ])
        present_dates = set()
        for att in attendance:
            if not att.check_out:
                raise UserError(_('An attendance has no check-out. Close it before syncing payroll.'))
            if att.check_out <= att.check_in:
                raise UserError(_('Invalid attendance interval detected.'))
            local_start = att.check_in.replace(tzinfo=ZoneInfo('UTC')).astimezone(tz).date()
            local_end = (att.check_out - timedelta(microseconds=1)).replace(tzinfo=ZoneInfo('UTC')).astimezone(tz).date()
            current = max(local_start, begin)
            while current <= min(local_end, end):
                present_dates.add(current)
                current += timedelta(days=1)

        leave_model = self.env['hr.leave']
        leaves = leave_model.search([
            ('employee_id', '=', employee.id), ('state', '=', 'validate'),
            ('request_date_from', '<=', end), ('request_date_to', '>=', begin),
        ])
        leave_dates = set()
        for leave in leaves:
            leave_type = leave.holiday_status_id
            name = (leave_type.name or '').lower()
            # Strict: treat only clearly identified approved annual leave as paid.
            # HR must classify other leave types separately before payroll.
            if not any(t in name for t in ('annual', 'vacation')):
                raise UserError(_('Approved non-annual leave %s needs HR classification before payroll.') % leave.display_name)
            if ('request_unit_half' in leave._fields and leave.request_unit_half) or (
                'request_unit_hours' in leave._fields and leave.request_unit_hours
            ):
                raise UserError(_('Partial-day annual leave %s requires manual reconciliation before payroll.') % leave.display_name)
            current = max(leave.request_date_from, begin)
            final = min(leave.request_date_to, end)
            while current <= final:
                if current in leave_dates:
                    raise UserError(_('Overlapping annual leave on %s.') % current)
                leave_dates.add(current)
                current += timedelta(days=1)
        overlap = present_dates & leave_dates
        if overlap:
            raise UserError(_('Attendance and annual leave overlap on %s. Correct HR records.') % min(overlap))

        calendar = employee.resource_calendar_id
        if not calendar:
            raise UserError(_('Employee has no working schedule. Configure it to distinguish rest from absent.'))
        scheduled_weekdays = {int(x.dayofweek) for x in calendar.attendance_ids}
        if not scheduled_weekdays:
            raise UserError(_('Working schedule has no attendance days.'))
        counts = Counter()
        current = begin
        while current <= end:
            if current in present_dates:
                counts['PRESENT'] += 1
            elif current in leave_dates:
                counts['ANNUAL'] += 1
            elif current.weekday() in scheduled_weekdays:
                counts['ABSENT'] += 1
            else:
                counts['REST'] += 1
            current += timedelta(days=1)
        if sum(counts.values()) != span:
            raise UserError(_('Worked-day reconciliation failed; no changes made.'))


        return counts

    def _dvz_version_vals(self, model_name):
        """Return the employment version/contract FK required by payroll rows.

        The installed Odoo 19 payroll fork uses a required version_id; older
        forks may use contract_id. Never invent an ID or omit a required FK.
        """
        self.ensure_one()
        model = self.env[model_name]
        result = {}
        for key in ('version_id', 'contract_id'):
            field = model._fields.get(key)
            if not field:
                continue
            candidate = self[key] if key in self._fields else False
            if not candidate and key == 'version_id' and 'contract_id' in self._fields:
                candidate = self.contract_id
            if not candidate and key == 'contract_id' and 'version_id' in self._fields:
                candidate = self.version_id
            if candidate and candidate._name != field.comodel_name:
                candidate = False
            if candidate:
                result[key] = candidate.id
            elif field.required:
                raise UserError(_(
                    'Payslip has no valid Employment Version/Contract for the employee and '
                    'payroll period. Select the correct Employment Version/Contract before '
                    'computing Worked Days.'
                ))
        return result

    def _dvz_worked_vals(self, counts):
        """Build native worked-day rows with the matching mandatory version."""
        self.ensure_one()
        model = self.env['hr.payslip.worked_days']
        columns = model._fields
        relation_vals = self._dvz_version_vals('hr.payslip.worked_days')
        values = []
        for code, label, order in [
            ('PRESENT', 'Attendance / Present (Paid)', 10),
            ('ANNUAL', 'Approved Annual Leave (Paid)', 20),
            ('REST', 'Rest Day (Unpaid)', 30),
            ('ABSENT', 'Absent (Unpaid)', 40),
        ]:
            qty = counts.get(code, 0)
            if not qty:
                continue
            vals = {
                'name': label,
                'code': code,
                'number_of_days': qty,
                'number_of_hours': 0.0,
                **relation_vals,
            }
            if 'sequence' in columns:
                vals['sequence'] = order
            values.append(vals)
        return values

    def action_dvz_sync_attendance(self):
        """Replace the default 25 payable days using actual HR evidence."""
        for slip in self:
            if slip.state != 'draft':
                raise UserError(_('Only draft payslips can be synchronized.'))
            counts = slip._dvz_attendance_snapshot()
            if counts is None:
                raise UserError(_('Select employee, Date From and Date To first.'))
            vals = slip._dvz_worked_vals(counts)
            # ORM commands, not raw SQL. This never changes source attendance.
            slip.write({'worked_days_line_ids': [(5, 0, 0)] + [(0, 0, row) for row in vals],
                        'dvz_days_synced': True,
                        'dvz_attendance_days': counts['PRESENT'],
                        'dvz_annual_days': counts['ANNUAL'],
                        'dvz_rest_days': counts['REST'],
                        'dvz_absent_days': counts['ABSENT']})
        return True

