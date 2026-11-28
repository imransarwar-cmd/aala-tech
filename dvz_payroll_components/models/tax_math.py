"""Dependency-free tax calculation helpers; brackets are sourced from approved HR configuration.

This module does NOT ship official rates; a tax manager must input and approve
FBR salary brackets for the applicable year and confirm exemptions/surcharges.
"""
from decimal import Decimal, ROUND_HALF_UP


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def progressive_tax(income, slabs):
    """slabs iterable: (lower, upper_or_None, fixed_tax, marginal_percent).

    Income is PKR annual taxable income. Overlapping/gapped slabs are rejected.
    Lower boundary is inclusive for formula purposes; tax at boundary is fixed tax.
    """
    income = money(income)
    if income <= 0:
        return Decimal('0.00')
    ordered = sorted(slabs, key=lambda b: money(b[0]))
    if not ordered:
        raise ValueError('No approved tax slabs configured')
    if money(ordered[0][0]) != 0:
        raise ValueError('The first tax slab must start at PKR 0')
    previous_upper = None
    for idx, (lower, upper, fixed, rate) in enumerate(ordered):
        lower = money(lower)
        upper = money(upper) if upper is not None else None
        if idx and (previous_upper is None or lower != previous_upper):
            raise ValueError('Tax slabs contain a gap or overlap')
        if upper is not None and upper <= lower:
            raise ValueError('Invalid tax slab range')
        if Decimal(str(rate)) < 0 or Decimal(str(rate)) > 100:
            raise ValueError('Tax slab percentage outside 0-100')
        if upper is None and idx != len(ordered) - 1:
            raise ValueError('Only final tax slab can be open-ended')
        previous_upper = upper
        if income <= upper if upper is not None else True:
            return money(money(fixed) + (income - lower) * Decimal(str(rate)) / 100)
    raise ValueError('No tax slab covers this income')


def monthly_withholding(annual_tax, already_withheld, periods_remaining):
    if int(periods_remaining) <= 0:
        raise ValueError('Remaining payroll periods must exceed zero')
    return money(max(Decimal('0'), money(annual_tax) - money(already_withheld)) / int(periods_remaining))
