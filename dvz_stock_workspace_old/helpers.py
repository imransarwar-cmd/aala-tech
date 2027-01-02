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
    """Keep native Stock valuation columns visible and retain their widgets."""
    if arch.tag != 'list' or 'dvz_stock_grid' not in arch.get('class', '').split():
        return
    for node in arch.findall('field'):
        name = node.get('name')
        if name == 'avg_cost':
            node.set('string', 'Unit Cost')
            node.set('optional', 'show')
        elif name == 'total_value':
            node.set('string', 'Total Value')
            node.set('optional', 'show')
            node.set('sum', 'Total Value')
        elif name == 'uom_id':
            node.set('optional', 'show')
        elif name == 'dvz_po_average':
            node.set('string', 'Purchase Avg. Cost')
            node.set('optional', 'hide')
        elif name in {'value_svl', 'stock_value', 'total_stock_value',
                      'dvz_buffer_qty', 'dvz_history_link'}:
            node.set('optional', 'hide')
        if name in {'inventory_reserved_qty', 'free_qty', 'incoming_qty', 'outgoing_qty',
                    'virtual_available', 'dvz_buffer_qty', 'dvz_alloc_project_ids',
                    'dvz_alloc_customer_ids', 'dvz_history_link', 'dvz_po_average', 'dvz_po_basis'}:
            previous = node.get('column_invisible')
            hidden = "context.get('to_date', False)"
            node.set('column_invisible', f"({previous}) or ({hidden})" if previous else hidden)
    for button in arch.xpath("//header/button[@name='action_dvz_manual_reserve' or @name='action_dvz_apply_po_average' or @string='Export Inventory Excel']"):
        previous = button.get('invisible')
        hidden = "context.get('to_date', False)"
        button.set('invisible', f"({previous}) or ({hidden})" if previous else hidden)
