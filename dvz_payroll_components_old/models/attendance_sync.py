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
    dvz_rest_days = fields.Float(string='Weekends', readonly=True, copy=False)
    dvz_absent_days = fields.Float(string='Unpaid Absence Days', readonly=True, copy=False)
    dvz_public_holiday_days = fields.Float(
        string='Public Holidays',
        readonly=True,
        copy=False
    )

    def _dvz_attendance_snapshot(self):
        """Read actual attendance and approved time off for this payslip period.

        Pakistan payroll uses the company's Friday/Saturday weekend policy.
        Other employees use their selected employment version's working calendar.
        Unrecorded working days are not assumed to be present or unpaid leave.
        This method does not change HR records or salary/tax formulas.
        """
        self.ensure_one()
        employee = self.employee_id
        begin, end = self.date_from, self.date_to
        if not employee or not begin or not end or end < begin:
            return None

        counts = Counter({code: 0.0 for code in (
            'PRESENT', 'ANNUAL', 'WEEKENDS', 'PUBLIC_HOLIDAY', 'ABSENT',
        )})
        version = self.version_id if 'version_id' in self._fields else False
        if not version and 'contract_id' in self._fields:
            version = self.contract_id
        calendar = (
            (version.resource_calendar_id if version and 'resource_calendar_id' in version._fields else False)
            or employee.resource_calendar_id
            or employee.company_id.resource_calendar_id
        )
        if not calendar:
            raise UserError(_('Please configure the employee working schedule.'))

        # Same local timezones as the Pakistan/KSA attendance imports.
        country = employee.country_id.code if employee.country_id else False
        tz = ZoneInfo({'PK': 'Asia/Karachi', 'SA': 'Asia/Riyadh'}.get(country)
                      or calendar.tz or employee.tz or 'UTC')
        utc = ZoneInfo('UTC')

        def boundary(day, timezone=tz):
            return datetime.combine(day, time.min, tzinfo=timezone).astimezone(utc).replace(tzinfo=None)

        dates = [begin + timedelta(days=i) for i in range((end - begin).days + 1)]
        period_start = boundary(begin)
        period_end = boundary(end + timedelta(days=1))

        # 1. Count unique local check-in dates, not the remaining calendar days.
        attendance = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('check_in', '>=', period_start),
            ('check_in', '<', period_end),
        ])
        present_dates = {
            att.check_in.replace(tzinfo=utc).astimezone(tz).date()
            for att in attendance if att.check_in
        }

        # 2. Actual scheduled weekends; no fixed monthly number of days.
        # All Pakistan rows in the source attendance workbook use Fri/Sat off.
        # KSA and other countries retain their own schedule (including 2-week rosters).
        work_lines = [line for line in calendar.attendance_ids
                      if not line.display_type and line.day_period != 'lunch'
                      and line.hour_to > line.hour_from]
        if country == 'PK':
            weekend_dates = {day for day in dates if day.weekday() in (4, 5)}
        else:
            if not work_lines:
                raise UserError(_('Please configure working days in the employee working schedule.'))
            two_weeks = calendar.two_weeks_calendar
            working_slots = {(int(line.dayofweek), line.week_type if two_weeks else False)
                             for line in work_lines}
            weekend_dates = set()
            for day in dates:
                week = str(self.env['resource.calendar.attendance'].get_week_type(day)) if two_weeks else False
                if (day.weekday(), week) not in working_slots:
                    weekend_dates.add(day)

        # 3. Public holidays configured in Odoo for the company/working calendar.
        # A full-day holiday is a separate category, never inferred from a missing check-in.
        holidays = self.env['resource.calendar.leaves'].search([
            ('resource_id', '=', False),
            ('time_type', '=', 'leave'),
            ('company_id', 'in', [False, employee.company_id.id]),
            ('calendar_id', 'in', [False, calendar.id]),
            ('date_from', '<', period_end),
            ('date_to', '>', period_start),
        ])
        holiday_dates = set()
        for day in dates:
            # Use the local midday of a full-day holiday to avoid a second day
            # being counted when the calendar and attendance timezones differ.
            midpoint = boundary(day) + timedelta(hours=12)
            if any(h.date_from <= midpoint < h.date_to for h in holidays):
                holiday_dates.add(day)

        # 4. Only approved Annual/Unpaid leave, using native fractional durations.
        annual_dates = Counter()
        unpaid_dates = Counter()
        leaves = self.env['hr.leave'].with_context(lang='en_US').search([
            ('employee_id', '=', employee.id),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', end),
            ('request_date_to', '>=', begin),
        ])
        for leave in leaves:
            name = (leave.holiday_status_id.name or '').strip().lower()
            if name in ('annual', 'annual leave', 'vacation', 'vacation leave'):
                target = annual_dates
            elif name in ('unpaid', 'unpaid leave', 'unpaid absence', 'leave without pay'):
                target = unpaid_dates
            else:
                continue

            current = max(begin, leave.request_date_from)
            final = min(end, leave.request_date_to)
            if leave.request_date_from == leave.request_date_to:
                target[current] += max(0.0, leave.number_of_days or 0.0)
                continue

            # Native per-day durations keep multi-day requests clipped to the
            # payslip dates, without counting their entire duration twice.
            leave_calendar = leave.resource_calendar_id or calendar
            leave_tz = ZoneInfo(leave_calendar.tz or str(tz))
            while current <= final:
                # Odoo stores validated leave intervals against holiday_id.
                days = employee._get_leave_days_data_batch(
                    boundary(current, leave_tz),
                    boundary(current + timedelta(days=1), leave_tz),
                    calendar=leave_calendar,
                    domain=[('holiday_id', '=', leave.id)],
                ).get(employee.id, {}).get('days', 0.0)
                if leave.holiday_status_id.request_unit == 'day' and days > 0:
                    days = 1.0
                # Native duration excludes public holidays unless the type opts in.
                if (current in holiday_dates
                        and not leave.holiday_status_id.include_public_holidays_in_duration):
                    days = 0.0
                target[current] += max(0.0, days)
                current += timedelta(days=1)

        # 5. Reconcile each date without double counting. Approved half-day leave
        # plus a recorded check-in produces 0.5 leave and 0.5 present.
        # Missing check-in without approved leave is not invented as an absence.
        for day in dates:
            annual = min(1.0, annual_dates[day])
            unpaid = min(1.0 - annual, unpaid_dates[day])
            counts['ANNUAL'] += annual
            counts['ABSENT'] += unpaid
            remaining = max(0.0, 1.0 - annual - unpaid)
            if day in present_dates:
                counts['PRESENT'] += remaining
            elif day in holiday_dates:
                counts['PUBLIC_HOLIDAY'] += remaining
            elif day in weekend_dates:
                counts['WEEKENDS'] += remaining

        return Counter({code: round(qty, 2) for code, qty in counts.items()})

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

        relation_vals = self._dvz_version_vals(
            'hr.payslip.worked_days'
        )

        values = []

        for code, label, order in [
            ('PRESENT', 'Attendance / Present (Paid)', 10),
            ('ANNUAL', 'Approved Annual Leave (Paid)', 20),
            ('WEEKENDS', 'Weekends', 30),
            ('PUBLIC_HOLIDAY', 'Public Holidays (Paid)', 40),
            ('ABSENT', 'Absent (Unpaid)', 50),
        ]:

            qty = round(counts.get(code, 0.0), 2)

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
        """Synchronize actual attendance, leave, weekends and holidays."""

        for slip in self:

            if slip.state != 'draft':
                raise UserError(
                    _('Only draft payslips can be synchronized.')
                )

            counts = slip._dvz_attendance_snapshot()

            if counts is None:
                raise UserError(
                    _('Select employee, Date From and Date To first.')
                )

            vals = slip._dvz_worked_vals(counts)

            slip.write({
                'worked_days_line_ids': (
                        [(5, 0, 0)]
                        + [(0, 0, row) for row in vals]
                ),
                'dvz_days_synced': True,
                'dvz_attendance_days': counts.get('PRESENT', 0.0),
                'dvz_annual_days': counts.get('ANNUAL', 0.0),
                'dvz_rest_days': counts.get('WEEKENDS', 0.0),
                'dvz_public_holiday_days': counts.get(
                    'PUBLIC_HOLIDAY', 0.0
                ),
                'dvz_absent_days': counts.get('ABSENT', 0.0),
            })

        return True

