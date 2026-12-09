import unittest
from datetime import date

# Same calendar arithmetic as payroll_period.cutoff_period, without Odoo dependencies.
def cutoff(today):
    if today.day <= 25:
        return (date(today.year-1, 12, 26) if today.month == 1 else date(today.year, today.month-1, 26), today.replace(day=25))
    return (today.replace(day=26), date(today.year+1, 1, 25) if today.month == 12 else date(today.year, today.month+1, 25))

class PayrollPeriodTests(unittest.TestCase):
    def test_december_early(self): self.assertEqual(cutoff(date(2026,12,9)), (date(2026,11,26),date(2026,12,25)))
    def test_december_26(self): self.assertEqual(cutoff(date(2026,12,26)), (date(2026,12,26),date(2027,1,25)))
    def test_january_1(self): self.assertEqual(cutoff(date(2027,1,1)), (date(2026,12,26),date(2027,1,25)))
    def test_february(self): self.assertEqual(cutoff(date(2028,2,25)), (date(2028,1,26),date(2028,2,25)))
    def test_25th(self): self.assertEqual(cutoff(date(2026,11,25)), (date(2026,10,26),date(2026,11,25)))
    def test_26th(self): self.assertEqual(cutoff(date(2026,11,26)), (date(2026,11,26),date(2026,12,25)))
