"""Received quantities and net purchase values in product units and company currency."""
from collections import defaultdict
from math import isfinite


def weighted_costs(lines):
    totals = defaultdict(lambda: [0., 0.])
    invalid = set()
    for pid, ordered, received, subtotal, rate, base_qty in lines:
        if ordered <= 0 or received <= 0 or received + 1e-8 < ordered:
            continue
        if rate <= 0 or base_qty <= 0 or subtotal < 0 or not all(
                isfinite(x) for x in (ordered, received, subtotal, rate, base_qty)):
            invalid.add(pid)
            continue
        totals[pid][0] += subtotal * (received / ordered) / rate
        totals[pid][1] += base_qty
    return {pid: value / units for pid, (value, units) in totals.items()
            if pid not in invalid and units > 0}
