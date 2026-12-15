"""Distribute a single product's references without pooling individual SO deliveries.

All input quantities are already in the product UoM. Costs have already been
allocated to this analytic account. No other company's data belongs here.
"""
from collections import defaultdict
from decimal import Decimal, ROUND_FLOOR
from math import fsum


def known_sum(values):
    parts = list(values)
    return None if None in parts else fsum(parts)


def difference(a, b):
    return a - b if a is not None and b is not None else None


def reference(qty, rate, sar):
    if not sar or qty is None:
        return None
    if not qty:
        return 0.0
    return None if rate is None else qty * rate


def shares(sales, targets=()):
    """Respect explicit line links first. Split only among eligible SO lines."""
    group = [s for s in sales if not targets or s['id'] in targets]
    if not group:
        return {}
    if len(group) == 1:
        return {group[0]['id']: 1.0}
    if any(s['ordered'] is None for s in group):
        # Neither the quantity nor its relative share is known. Never drop the
        # SO line or duplicate costs while the original units are being fixed.
        return {group[0]['id']: 1.0}
    weights = {s['id']: max(s['ordered'], 0.0) for s in group}
    total = fsum(weights.values())
    if total == 0:
        # A zero-quantity group has no defensible quantity ratio. Keep totals once.
        return {group[0]['id']: 1.0}
    return {key: weight / total for key, weight in weights.items() if weight}


def split_money(amount, weights, rounding):
    """Largest remainders, stable in SO sequence. Signed credits stay signed."""
    if not weights:
        return {}
    if len(weights) == 1:
        return {next(iter(weights)): amount}
    quantum = Decimal(str(rounding))
    value = Decimal(str(abs(amount)))
    units = int(value // quantum)
    fractions = [Decimal(str(frac)) for frac in weights.values()]
    total = sum(fractions)
    ideals = [units * frac / total for frac in fractions]
    assigned = [int(x.to_integral_value(rounding=ROUND_FLOOR)) for x in ideals]
    order = sorted(range(len(ideals)), key=lambda i: ideals[i] - assigned[i], reverse=True)
    for i in order[:units - sum(assigned)]:
        assigned[i] += 1
    pieces = [n * quantum for n in assigned]
    # Preserve sub-cent source precision if analytic entries use more decimals.
    pieces[order[0]] += value - units * quantum
    sign = -1 if amount < 0 else 1
    return {line_id: sign * float(part) for line_id, part in zip(weights, pieces)}


def _parts(records, sales, rounding=None):
    grouped = defaultdict(list)
    cache = {}
    fallback = {}
    cumulative = defaultdict(Decimal)
    previous = defaultdict(dict)
    for rec in records:
        links = frozenset(rec.get('targets', ()))
        if links not in cache:
            cache[links] = shares(sales, links)
        weights = cache[links]
        if rounding:
            # Round each shared category total once. Successive one-cent
            # postings must not all award their remainder to the same line.
            key = (links, rec['category'])
            cumulative[key] += Decimal(str(rec['amount']))
            now = split_money(float(cumulative[key]), weights, rounding)
            money = {sid: value - previous[key].get(sid, 0.0) for sid, value in now.items()}
            previous[key] = now
        for sid, factor in weights.items():
            part = dict(rec)
            if links not in fallback:
                eligible = [sale for sale in sales if not links or sale['id'] in links]
                fallback[links] = (len(eligible) > 1 and
                                   (any(sale['ordered'] is None for sale in eligible)
                                    or not any((sale['ordered'] or 0) > 0 for sale in eligible)))
            part['no_basis'] = fallback[links]
            for name in ('ordered', 'received', 'full_ordered', 'full_received', 'quantity', 'amount'):
                if part.get(name) is not None:
                    part[name] *= factor
            if rounding:
                part['amount'] = money[sid]
            grouped[sid].append(part)
    return grouped


def _stock_quantities(lines, closed, stock_balance):
    """Use the same product-level lock rule, even if identical items ship unevenly."""
    if closed or len(lines) <= 1 or any(value is None for value in lines):
        return [stock_balance(value, 0.0, closed) for value in lines]
    net = stock_balance(fsum(lines), 0.0, False)
    if not net:
        return [0.0] * len(lines)
    # Unlocked excess on one row can cover a shortage on another row of the
    # same product. Report only the net usage, on the actual shortfall rows.
    shortages = [min(0.0, value) for value in lines]
    total = fsum(shortages)
    return [net * shortage / total for shortage in shortages]


def allocate_product(sales, purchases, sources, *, closed, sar, rounding, stock_balance,
                     latest_rate):
    """Return one row for each original line, including lines with no sources."""
    if not sales:
        return {}
    by_po = _parts(purchases, sales)
    by_source = _parts(sources, sales, rounding)
    results = {}
    differences = []
    for sale in sales:
        sid = sale['id']
        orders = by_po[sid]
        ledger = by_source[sid]
        purchased = known_sum(po['ordered'] for po in orders)
        received = known_sum(po['received'] for po in orders)
        price = known_sum(po['amount'] for po in orders)
        ordered, delivered = sale['ordered'], sale['delivered']
        differences.append(difference(purchased, delivered))
        accounting_qty = known_sum(src['quantity'] for src in ledger)
        posted = fsum(src['amount'] for src in ledger)
        direct = fsum(src['amount'] for src in ledger if src['category'] == 'direct')
        indirect = fsum(src['amount'] for src in ledger if src['category'] != 'direct')
        linked = [po for po in orders if po.get('linked')]
        billed_receipts = known_sum(po['received'] for po in linked)
        accounting_rate = posted / accounting_qty if accounting_qty else None
        receipt_amount = (billed_receipts * accounting_rate
                          if accounting_rate is not None and billed_receipts is not None else None)
        if orders:
            rate = price / purchased if sar and price is not None and purchased and purchased > 0 else None
        else:
            rate = latest_rate() if sar else None
        warnings = []
        if any(part['no_basis'] for part in orders + ledger):
            warnings.append('No usable ordered quantity ratio. Shared totals appear once on the first eligible row.')
        if not sar:
            warnings.append('SAR costing references require a SAR company currency.')
        if None in (ordered, delivered, purchased, received):
            warnings.append('A sale, delivery or purchase quantity has an incompatible UoM.')
        if rate is None:
            warnings.append('Unit cost unavailable: no matching priced PO/stock source or unsupported currency.')
        quantities = {
            'so_ordered_qty': ordered,
            'so_delivered_qty': delivered,
            'so_to_deliver_qty': difference(ordered, delivered),
            'po_ordered_qty': purchased,
            'po_received_qty': received,
            'po_to_receive_qty': difference(purchased, received),
            'qty_to_order': difference(ordered, purchased),
            'unit_cost': rate,
            'po_ordered_amount': reference(purchased, rate, sar),
            'so_delivered_amount': reference(delivered, rate, sar),
        }
        categories = {source['category'] for source in ledger}
        results[sid] = {
            'report': quantities, 'warnings': warnings, 'sources': ledger, 'orders': orders,
            'amount': posted, 'direct_cost': direct, 'indirect_cost': indirect,
            'category': ('mixed' if len(categories) > 1 else next(iter(categories), False)),
            'quantity': accounting_qty, 'po_received_amount': receipt_amount,
            'po_full_ordered_qty': known_sum(po['full_ordered'] for po in linked),
            'po_full_received_qty': known_sum(po['full_received'] for po in linked),
            # Stock Qty follows this SO's lock. Keep each negative line intact.
            'receipt_stock_qty': stock_balance(
                billed_receipts, sale.get('so_native_delivered', delivered), sale.get('locked', closed),
            ),
        }
    balances = _stock_quantities(differences, closed, stock_balance)
    for row, stock in zip(results.values(), balances):
        stock_rate = latest_rate() if sar and (stock or not row['orders']) else None
        if stock and stock_rate is None:
            row['warnings'].append('Stock cost unavailable: no priced latest inward receipt/vendor bill.')
        row['report_stock_rate'] = stock_rate or 0.0
        row['report'].update(stock_qty=stock, stock_amount=reference(stock, stock_rate, sar))
    return results
