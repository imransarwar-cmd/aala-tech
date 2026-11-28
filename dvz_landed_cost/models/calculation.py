def summarize(rows):
    """Rows: product, move, quantity in product UOM, base value, allocated cost."""
    moves = {}
    for product, move, qty, base, extra in rows:
        key = (product, move)
        if key not in moves:
            moves[key] = [qty, base, 0.0]
        elif moves[key][:2] != [qty, base]:
            raise ValueError('Inconsistent quantity or original value for a stock move.')
        moves[key][2] += extra
    totals = {}
    for (product, move), (qty, base, extra) in moves.items():
        vals = totals.setdefault(product, [0.0, 0.0, 0.0])
        vals[0] += qty
        vals[1] += base
        vals[2] += extra
    return totals
