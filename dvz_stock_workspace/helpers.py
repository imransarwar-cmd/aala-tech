"""Stock report search normalization. Keep saved filters and other views intact."""
import ast

CANONICAL = {k + '_id': 'dvz_product_' + k + '_id'
             for k in ('brand', 'system', 'department')}


def normalize_search(arch):
    # Only act on the marked stock search view. Keep unrelated groupings.
    if not arch.xpath("//filter[@name='dvz_ws_department']"):
        return
    if arch.xpath("//filter[@name='classification_missing']"):
        for duplicate in arch.xpath("//filter[@name='dvz_ws_missing']"):
            duplicate.getparent().remove(duplicate)
    for field in CANONICAL.values():
        canonical = arch.xpath("//filter[@name=$name]", name='classification_' + field.removeprefix('dvz_product_').removesuffix('_id'))
        if not canonical:
            canonical = arch.xpath("//filter[@name=$name]", name='dvz_ws_' + field[12:-3])
        if not canonical:
            continue
        for node in list(arch.xpath('//filter[@context]')):
            if node is canonical[0]:
                continue
            try:
                ctx = ast.literal_eval(node.get('context'))
            except (SyntaxError, ValueError):
                continue
            if not isinstance(ctx, dict) or node.get('domain') not in (None, '[]'):
                continue
            group = ctx.get('group_by')
            if isinstance(group, (tuple, list)) and len(group) == 1:
                group = group[0]
            if isinstance(group, str) and CANONICAL.get(group, group) == field:
                node.getparent().remove(node)
        for node in arch.xpath('//field[@name=$name]', name=field)[1:]:
            node.getparent().remove(node)


def stock_column_defaults(arch):
    """Apply only to the stock report after optional valuation modules extend it."""
    if arch.tag != 'list' or 'dvz_stock_grid' not in arch.get('class', '').split():
        return
    for node in arch.findall('field'):
        if node.get('name') == 'avg_cost':
            node.set('string', 'Valuation Unit Cost')
            node.set('optional', 'hide')
        if node.get('name') in {'uom_id', 'total_value', 'value_svl', 'stock_value',
                                 'total_stock_value', 'dvz_buffer_qty', 'dvz_history_link'} or (
                node.get('string') == 'Total Value'):
            node.set('optional', 'hide')
