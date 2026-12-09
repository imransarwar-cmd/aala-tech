"""Pure, deterministic aggregation of already-authorized accounting snapshots.

This module deliberately has no Odoo dependency. Amounts have already been
allocated and converted by accounting; never allocate, convert or re-tax them
here. Source IDs identify postings, not products, dates, quantities or prices.
"""

from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from math import fsum, isfinite


def project_distribution_percent(distribution, account_id):
    """Return the selected analytic account's original PO-line share, 0..100.

    Composite keys identify accounts in different analytic plans. A key's
    percentage applies once to every account it contains; it is not divided by
    the number of IDs. Partial distributions are never normalized to 100%.
    Missing distributions/accounts return zero. Malformed data raises instead
    of fabricating a project quantity.
    """
    if account_id is None or account_id is False or account_id == 0 or account_id == '':
        return 0.0
    target = str(account_id).strip()
    if isinstance(account_id, bool) or not target.isdecimal() or int(target) <= 0:
        raise ValueError('The selected analytic account ID must be a positive integer.')
    target = int(target)
    if distribution is None or distribution is False:
        return 0.0
    if not isinstance(distribution, Mapping):
        raise ValueError('The PO analytic distribution must be an account-to-percentage mapping.')
    total = Decimal('0')
    for key, value in distribution.items():
        tokens = [token.strip() for token in str(key).split(',')]
        if any(not token.isdecimal() or int(token) <= 0 for token in tokens):
            raise ValueError('The PO analytic distribution contains an invalid account key.')
        if isinstance(value, bool) or value is None:
            raise ValueError('The PO analytic distribution contains an invalid percentage.')
        try:
            percent = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValueError('The PO analytic distribution contains an invalid percentage.') from None
        if not percent.is_finite() or not Decimal('0') <= percent <= Decimal('100'):
            raise ValueError('PO analytic percentages must be finite values from 0 to 100.')
        if target in {int(token) for token in tokens}:
            total += percent
    if total > Decimal('100'):
        raise ValueError('The selected project share exceeds 100% in the PO analytic distribution.')
    return float(total)


def quantity_rate_amount(quantity, unit_rate, *, quantity_valid=True, rate_valid=True):
    """Reference amount only; never reallocate money or round the quantity."""
    if not quantity_valid or not rate_valid or quantity is None or unit_rate is None:
        return 0.0, False
    try:
        amount = quantity * unit_rate
        if not all(isfinite(value) for value in (quantity, unit_rate, amount)):
            return 0.0, False
    except (TypeError, ValueError, OverflowError):
        return 0.0, False
    return amount, True


def unique_cost_rows(rows):
    """Keep each analytic source once without conflating partial bills/credits."""
    seen = {}
    result = []
    identity_fields = (
        'product_id', 'expense_account_id', 'amount', 'quantity', 'uom_id',
        'category', 'po_line_id', 'move_id', 'journal_item_id',
    )
    for original in rows:
        row = dict(original)
        source_id = row.get('source_id')
        if not source_id:
            raise ValueError('Every cost row needs an analytic source ID.')
        previous = seen.get(source_id)
        if previous is not None:
            if any(previous.get(key) != row.get(key) for key in identity_fields):
                raise ValueError('Conflicting values for analytic source %s.' % source_id)
            continue
        seen[source_id] = row
        result.append(row)
    return result


def _unique_context_rows(rows, kind):
    result = {}
    for original in rows:
        row = dict(original)
        identifier = row.get('id')
        if not identifier:
            raise ValueError('Every %s quantity row needs its original line ID.' % kind)
        previous = result.get(identifier)
        if previous is not None and previous != row:
            raise ValueError('Conflicting %s quantities for line %s.' % (kind, identifier))
        result[identifier] = row
    return result


def _sum_quantity(rows, key):
    values = [row.get(key) for row in rows]
    if any(value is None for value in values):
        return 0.0, False
    return fsum(values), True


def aggregate_cost_rows(rows, sale_lines=(), purchase_lines=()):
    """Return one product row, or one account/UoM row for no-product costs.

    All quantities must already be normalized to the group UoM. Only
    ``po_ordered_qty`` and ``po_received_qty`` are scaled by the original PO
    line's selected project share. Accounting ``quantity`` and actual
    ``so_delivered_qty`` are not multiplied by that share. Raw audit quantities
    ``po_full_ordered_qty`` and ``po_full_received_qty`` use that same UoM.
    ``None``
    denotes an unsafe conversion; its amount remains fully represented while
    the corresponding aggregate quantity is unavailable. Context quantities
    are counted by unique original SO/PO line ID, never by bill count.
    """
    unique_rows = unique_cost_rows(rows)
    sales = _unique_context_rows(sale_lines, 'SO')
    purchases = _unique_context_rows(purchase_lines, 'PO')
    sales_by_product = defaultdict(list)
    for sale_line in sales.values():
        if sale_line.get('product_id'):
            sales_by_product[sale_line['product_id']].append(sale_line)

    grouped = defaultdict(list)
    for row in unique_rows:
        if row.get('product_id'):
            key = ('product', row['product_id'])
        elif row.get('expense_account_id'):
            # Unrelated expense accounts and incompatible units must not merge.
            key = ('expense', row['expense_account_id'], row.get('uom_id') or 0)
        else:
            key = ('source', row['source_id'])
        grouped[key].append(row)

    groups = []
    for key, source_rows in grouped.items():
        first = source_rows[0]
        product_id = first.get('product_id') or False
        quantity, accounting_valid = _sum_quantity(source_rows, 'quantity')
        uom_ids = {row.get('uom_id') or False for row in source_rows}
        warnings = {row.get('quantity_warning') for row in source_rows if row.get('quantity_warning')}
        if len(uom_ids) > 1:
            accounting_valid = False
            quantity = 0.0
            warnings.add('Accounting quantities have incompatible units; open the source rows.')
        if not accounting_valid:
            warnings.add('Accounting quantity and allocated unit cost are unavailable because a unit conversion is unsafe.')

        po_line_ids = sorted({row['po_line_id'] for row in source_rows if row.get('po_line_id')})
        relevant_purchases = [purchases[line_id] for line_id in po_line_ids if line_id in purchases]
        missing_purchase = any(line_id not in purchases for line_id in po_line_ids)
        if any(row.get('product_id') != product_id for row in relevant_purchases):
            raise ValueError('A purchase line belongs to a different product.')
        so_rows = sales_by_product.get(product_id, [])
        delivered, delivered_valid = _sum_quantity(so_rows, 'so_delivered_qty')
        ordered, ordered_valid = _sum_quantity(relevant_purchases, 'po_ordered_qty')
        received, received_valid = _sum_quantity(relevant_purchases, 'po_received_qty')
        full_ordered, full_ordered_valid = _sum_quantity(relevant_purchases, 'po_full_ordered_qty')
        full_received, full_received_valid = _sum_quantity(relevant_purchases, 'po_full_received_qty')
        if missing_purchase:
            ordered = received = full_ordered = full_received = 0.0
            ordered_valid = received_valid = full_ordered_valid = full_received_valid = False
        for context_row in list(so_rows) + relevant_purchases:
            if context_row.get('quantity_warning'):
                warnings.add(context_row['quantity_warning'])
        if not delivered_valid:
            warnings.add('SO delivered quantity is unavailable because a unit conversion is unsafe.')
        if not ordered_valid or not received_valid:
            warnings.add('Project PO quantities are unavailable because a linked line or unit conversion is unavailable.')
        if not full_ordered_valid or not full_received_valid:
            warnings.add('Full PO audit quantities are unavailable because a linked line or unit conversion is unavailable.')

        amount = fsum(row['amount'] for row in source_rows)
        unit_cost_available = accounting_valid and bool(quantity)
        if accounting_valid and not quantity and amount:
            warnings.add('Allocated unit cost is unavailable because net accounting quantity is zero.')
        direct = fsum(row['amount'] for row in source_rows if row.get('category') == 'direct')
        indirect = fsum(row['amount'] for row in source_rows if row.get('category') != 'direct')
        categories = {row.get('category') for row in source_rows}
        dates = sorted({str(row['date']) for row in source_rows if row.get('date')})
        descriptions = list(dict.fromkeys(row.get('description') for row in source_rows if row.get('description')))
        group = {
            'key': key,
            'product_id': product_id,
            'product_name': first.get('product_name') or '',
            'product_code': first.get('product_code') or '',
            'expense_account_id': first.get('expense_account_id') if not product_id else False,
            'uom_id': next(iter(uom_ids)) if len(uom_ids) == 1 else False,
            'category': next(iter(categories)) if len(categories) == 1 else 'mixed',
            'date': dates[-1] if dates else False,
            'description': '\n'.join(descriptions),
            'amount': amount,
            'direct_cost': direct,
            'indirect_cost': indirect,
            'quantity': quantity,
            'unit_cost': amount / quantity if accounting_valid and quantity else 0.0,
            'accounting_quantity_valid': accounting_valid,
            'unit_cost_available': unit_cost_available,
            'so_delivered_qty': delivered,
            'so_quantity_valid': delivered_valid,
            'po_ordered_qty': ordered,
            'po_ordered_quantity_valid': ordered_valid,
            'po_received_qty': received,
            'po_received_quantity_valid': received_valid,
            'po_full_ordered_qty': full_ordered,
            'po_full_ordered_quantity_valid': full_ordered_valid,
            'po_full_received_qty': full_received,
            'po_full_received_quantity_valid': full_received_valid,
            'quantity_warning': '\n'.join(sorted(warnings)),
            'source_ids': sorted(row['source_id'] for row in source_rows),
            'source_line_ids': sorted({row['line_id'] for row in source_rows if row.get('line_id')}),
            'po_line_ids': po_line_ids,
            'purchase_ids': sorted({row['purchase_id'] for row in source_rows if row.get('purchase_id')}),
            'move_ids': sorted({row['move_id'] for row in source_rows if row.get('move_id')}),
            'partner_ids': sorted({row['partner_id'] for row in source_rows if row.get('partner_id')}),
        }
        groups.append(group)

    groups.sort(key=lambda group: (
        not bool(group['product_id']), group['product_code'].casefold(),
        group['product_name'].casefold(), str(group['key']),
    ))
    for number, group in enumerate(groups, 1):
        group['row_number'] = number
    return groups
