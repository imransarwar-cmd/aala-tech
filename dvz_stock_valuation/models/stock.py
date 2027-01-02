"""Extend native Stock reporting; never replace the native valuation engine."""
import ast
from collections import defaultdict
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

METHODS = [
    ('standard', 'Standard Price'),
    ('average', 'Average Cost (AVCO)'),
    ('fifo', 'First In First Out (FIFO)'),
]
METHOD_FIELD = 'dvz_stock_cost_method'
VALUE_AGG = 'total_value:sum'
CLASSIFICATION_GROUPS = ('dvz_product_department_id', 'dvz_product_system_id',
                         'dvz_product_brand_id', 'categ_id', 'uom_id', 'lot_valuated')


class StockValuationProduct(models.Model):
    _inherit = 'product.product'

    # The effective method is company-dependent and computed by stock_account.
    # This is only a searchable/groupable facade; nothing is stored or changed.
    dvz_stock_cost_method = fields.Selection(
        METHODS, string='Costing Method', compute='_compute_dvz_stock_cost_method',
        search='_search_dvz_stock_cost_method', groups='stock.group_stock_manager',
        help='Effective Odoo costing method for the selected company, not a separate costing setting.')

    @api.depends('cost_method')
    @api.depends_context('company')
    def _compute_dvz_stock_cost_method(self):
        for product in self:
            product.dvz_stock_cost_method = product.cost_method

    @api.model
    def _search_dvz_stock_cost_method(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            return NotImplemented
        if operator in ('=', '!='):
            values = {value}
        else:
            values = set(value or [])
        positive = operator in ('=', 'in')
        # Native stock uses effective category / company defaults. A domain
        # on category.property_cost_method alone would misclassify defaults.
        products = self.with_context(active_test=False).search([('is_storable', '=', True)])
        ids = []
        for start in range(0, len(products), 800):
            batch = products[start:start + 800]
            ids.extend(p.id for p in batch if (p.cost_method in values) == positive)
        return [('id', 'in', ids)]

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        result = super().fields_get(allfields=allfields, attributes=attributes)
        # Odoo normally marks non-stored monetary fields as non-aggregatable.
        # The backend extension below implements precisely this native sum.
        if 'total_value' in result and (attributes is None or 'aggregator' in attributes):
            result['total_value']['aggregator'] = 'sum'
        if METHOD_FIELD in result and self.env.user.has_group('stock.group_stock_manager') and (attributes is None or 'groupable' in attributes):
            result[METHOD_FIELD]['groupable'] = True
        return result

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'search' and arch.xpath("//filter[@name='dvz_valuation_group_method']"):
            # The existing classification and Workspace addons already supply
            # most dimensions; retain their existing IDs, filters and favorites.
            for field in CLASSIFICATION_GROUPS:
                matching = []
                for node in arch.xpath('//filter[@context]'):
                    try:
                        context = ast.literal_eval(node.get('context'))
                    except (TypeError, ValueError, SyntaxError):
                        continue
                    group = context.get('group_by') if isinstance(context, dict) else None
                    if isinstance(group, (list, tuple)) and len(group) == 1:
                        group = group[0]
                    if group == field and node.get('domain') in (None, '[]'):
                        matching.append(node)
                # Remove only our redundant fallback, never another addon's
                # existing filter or saved-search XMLID.
                if len(matching) > 1:
                    for node in matching:
                        if node.get('name', '').startswith('dvz_valuation_group_'):
                            node.getparent().remove(node)
        return arch, view

    @api.model
    def _read_group(self, domain, groupby=(), aggregates=(), having=(),
                    offset=0, limit=None, order=None):
        """Only supplement two missing native reporting capabilities.

        All normal groups and other queries use Odoo's original ORM. A computed
        value cannot be SQL-summed or stored for multiple dates/warehouses;
        group real accessible product IDs using Odoo, then sum their existing
        native total_value in exactly the same context.
        """
        groupby, aggregates = tuple(groupby), tuple(aggregates)
        special_method = METHOD_FIELD in groupby
        special_value = VALUE_AGG in aggregates
        if not (special_method or special_value):
            return super()._read_group(domain, groupby, aggregates, having=having,
                                       offset=offset, limit=limit, order=order)
        if special_method and not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Inventory manager access is required for costing method groups.'))
        # The stock list does not send HAVING on its computed reporting fields.
        # Avoid silently applying an SQL condition to a different measure.
        if having:
            raise UserError(_('Aggregate conditions are not supported for computed stock valuation groups.'))
        if special_method:
            return self._dvz_read_group_cost_method(domain, groupby, aggregates,
                                                    offset=offset, limit=limit, order=order)
        # Support native collapsed group subtotals with records from the entire
        # group, not just the visible page. Other aggregates are unmodified.
        native_aggregates = [agg for agg in aggregates if agg != VALUE_AGG]
        if 'id:recordset' not in native_aggregates:
            native_aggregates.append('id:recordset')
        sort_value = bool(order and re.fullmatch(r'\s*total_value(?::sum)?(?:\s+(?:ASC|DESC))?\s*',
                                                  order, flags=re.I))
        if order and 'total_value' in order and not sort_value:
            raise UserError(_('Sort valuation groups by a single Total Value column or by their group name.'))
        raw = super()._read_group(
            domain, groupby, native_aggregates, offset=0 if sort_value else offset,
            limit=None if sort_value else limit, order=None if sort_value else order)
        idx = len(groupby) + native_aggregates.index('id:recordset')
        product_ids = list(dict.fromkeys(i for row in raw for i in row[idx].ids))
        value_by_id = {}
        for start in range(0, len(product_ids), 500):
            batch = self.browse(product_ids[start:start + 500])
            value_by_id.update({p['id']: p['total_value'] for p in batch.read(['total_value'])})
        result = []
        for row in raw:
            group_values = row[:len(groupby)]
            native_values = dict(zip(native_aggregates, row[len(groupby):]))
            native_values[VALUE_AGG] = sum(value_by_id[i] for i in row[idx].ids)
            result.append(tuple(group_values) + tuple(native_values[a] for a in aggregates))
        if sort_value:
            value_idx = len(groupby) + aggregates.index(VALUE_AGG)
            result.sort(key=lambda row: row[value_idx], reverse='desc' in order.lower())
            return result[offset:None if limit is None else offset + limit]
        return result

    def _dvz_read_group_cost_method(self, domain, groupby, aggregates, offset=0,
                                    limit=None, order=None):
        """Partition native method values, then let the standard ORM group each
        partition. This also permits nested grouping (e.g. method > department).
        No database column stores a company-dependent valuation method.
        """
        position = groupby.index(METHOD_FIELD)
        other = tuple(field for field in groupby if field != METHOD_FIELD)
        buckets = defaultdict(list)
        products = self.search(domain)
        for start in range(0, len(products), 800):
            for product in products[start:start + 800]:
                buckets[product.cost_method or False].append(product.id)
        result = []
        for method, ids in buckets.items():
            rows = self._read_group([('id', 'in', ids)], other, aggregates)
            for row in rows:
                result.append(row[:position] + (method,) + row[position:])
        # Deterministic pagination over the small set of costing methods and
        # any nested native dimensions. Never page each partition separately.
        # Group values (possibly recordsets) cannot be directly compared.
        def group_label(row):
            labels = []
            for i, value in enumerate(row[:len(groupby)]):
                if i == position:
                    labels.append(str(dict(METHODS).get(value, value) or '').casefold())
                elif hasattr(value, 'display_name'):
                    labels.append(str(value.display_name or '').casefold())
                else:
                    labels.append(str(value or '').casefold())
            return tuple(labels)
        if order and VALUE_AGG in aggregates and re.fullmatch(
                r'\s*total_value(?::sum)?(?:\s+(?:ASC|DESC))?\s*', order, flags=re.I):
            result.sort(key=lambda row: row[len(groupby) + aggregates.index(VALUE_AGG)],
                        reverse='desc' in order.lower())
        else:
            result.sort(key=group_label,
                        reverse=bool(order and re.fullmatch(
                            r'\s*'+METHOD_FIELD+r'\s+DESC\s*', order, flags=re.I)))
        return result[offset:None if limit is None else offset + limit]
