"""Extend native Stock reporting; never replace the native valuation engine."""
import ast
from collections import defaultdict
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_round

METHODS = [
    ('standard', 'Standard Price'),
    ('average', 'Average Cost (AVCO)'),
    ('fifo', 'First In First Out (FIFO)'),
]
METHOD_FIELD = 'dvz_stock_cost_method'
VALUE_AGG = 'total_value:sum'
PO_AVG_FIELD = 'dvz_po_average'
REPORT_VALUE_FIELD = 'dvz_report_total_value'
SUM_AGGREGATES = {VALUE_AGG, f'{PO_AVG_FIELD}:sum', f'{REPORT_VALUE_FIELD}:sum'}
CURRENCY_FIELD = 'company_currency_id'
# Odoo 19 automatically requests array_agg_distinct for the currency field
# alongside a monetary sum in a grouped list. Native Stock computes both
# the amount and its currency in the valuation context (neither is stored).
CURRENCY_AGGS = {
    f'{CURRENCY_FIELD}:{operation}'
    for operation in ('array_agg_distinct', 'array_agg', 'recordset', 'count', 'count_distinct')
}
CLASSIFICATION_GROUPS = ('dvz_product_department_id', 'dvz_product_system_id',
                         'dvz_product_brand_id', 'categ_id', 'uom_id', 'lot_valuated')


def configure_valuation_columns(arch):
    """Keep required columns visible, ordered, and preserve native widgets.

    Current stock shows the existing purchase average. Historical stock shows
    the native date-context unit valuation instead of today's purchase average.
    The current report estimate is separate from native valuation; historical
    totals use the native historical value.
    """
    columns = {node.get('name'): node for node in arch.findall('field')}
    purchase = columns.get('dvz_po_average')
    historical = columns.get('avg_cost')
    quantity = columns.get('qty_available')
    value = columns.get(REPORT_VALUE_FIELD)
    native_value = columns.get('total_value')
    if purchase is not None:
        purchase.set('string', 'Avg. Cost')
        purchase.set('sum', 'Sum of Avg. Cost (reference only)')
        purchase.set('column_invisible', "context.get('to_date', False)")
        purchase.attrib.pop('optional', None)
    if historical is not None:
        historical.set('string', 'Avg. Cost (Valuation)')
        historical.set('column_invisible', "not context.get('to_date', False)")
        historical.attrib.pop('optional', None)
        historical.attrib.pop('sum', None)
    if quantity is not None:
        quantity.set('string', 'On Hand')
        quantity.attrib.pop('optional', None)
        quantity.attrib.pop('column_invisible', None)
    if value is not None:
        value.set('string', 'Total Value')
        value.set('sum', 'Total Value')
        value.attrib.pop('optional', None)
        value.attrib.pop('column_invisible', None)
    if native_value is not None:
        native_value.set('string', 'Native Valuation')
        native_value.set('sum', 'Native Valuation')
        native_value.set('optional', 'hide')
        native_value.attrib.pop('column_invisible', None)
    if quantity is not None:
        # Both cost fields use mutually exclusive visibility. Whichever is
        # applicable is immediately followed by On Hand and Total Value.
        if purchase is not None:
            quantity.addprevious(purchase)
        if historical is not None:
            quantity.addprevious(historical)
        if value is not None:
            quantity.addnext(value)


class StockValuationProduct(models.Model):
    _inherit = 'product.product'

    # The effective method is company-dependent and computed by stock_account.
    # This is only a searchable/groupable facade; nothing is stored or changed.
    dvz_stock_cost_method = fields.Selection(
        METHODS, string='Costing Method', compute='_compute_dvz_stock_cost_method',
        search='_search_dvz_stock_cost_method', groups='stock.group_stock_manager',
        help='Effective Odoo costing method for the selected company, not a separate costing setting.')

    # Reporting only. Never write standard_price, stock, or Odoo total_value.
    dvz_report_total_value = fields.Monetary(
        string='Total Value', compute='_compute_dvz_report_total_value',
        currency_field=CURRENCY_FIELD, groups='stock.group_stock_manager',
        help='Current report: displayed purchase Avg. Cost multiplied by On Hand. '
             'The purchase cost is for the current company; use one active company '
             'for reliable valuation. This is a reporting estimate, not accounting '
             'valuation. Inventory at Date uses native historical valuation.')

    @api.depends('dvz_po_average', 'qty_available', 'total_value')
    @api.depends_context('company', 'uid', 'to_date', 'warehouse_id', 'location',
                         'allowed_company_ids', 'lot_id', 'owner_id', 'package_id', 'from_date')
    def _compute_dvz_report_total_value(self):
        historical = bool(self.env.context.get('to_date'))
        currency = self.env.company.currency_id
        for product in self:
            if historical:
                product.dvz_report_total_value = product.total_value
            else:
                # Match the two-decimal purchase average shown in the list.
                unit_cost = float_round(product.dvz_po_average or 0.0, precision_digits=2)
                product.dvz_report_total_value = currency.round(unit_cost * product.qty_available)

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
        if attributes is None or 'aggregator' in attributes:
            for field in ('total_value', PO_AVG_FIELD, REPORT_VALUE_FIELD):
                if field in result:
                    result[field]['aggregator'] = 'sum'
        if METHOD_FIELD in result and self.env.user.has_group('stock.group_stock_manager') and (attributes is None or 'groupable' in attributes):
            result[METHOD_FIELD]['groupable'] = True
        return result

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        is_valuation_grid = 'dvz_valuation_grid' in arch.get('class', '').split()
        if view_type == 'list' and is_valuation_grid:
            configure_valuation_columns(arch)
        elif view_type == 'list' and 'dvz_stock_grid' in arch.get('class', '').split():
            # Native accounting fields are still available to their original
            # widgets/contexts. Hide them only on the ordinary workspace list.
            for node in arch.xpath("//list/field"):
                if node.get('name') in {'avg_cost', 'total_value', 'cost_method',
                                        'value_svl', 'stock_value', 'total_stock_value'}:
                    node.set('column_invisible', 'True')
                    node.attrib.pop('optional', None)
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
        group real accessible product IDs using Odoo, then sum native valuation and report estimates
        in exactly the same context.
        """
        groupby, aggregates = tuple(groupby), tuple(aggregates)
        special_method = METHOD_FIELD in groupby
        value_aggregates = SUM_AGGREGATES.intersection(aggregates)
        currency_aggregates = CURRENCY_AGGS.intersection(aggregates)
        if not (special_method or value_aggregates or currency_aggregates):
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
        # Group only SQL-compatible data in the native ORM. Reconstruct the
        # computed monetary sum AND the native currency metadata from real
        # product IDs. Odoo 19's web_read_group requests both in the same RPC.
        # Other aggregates remain delegated to the original ORM.
        computed_aggregates = currency_aggregates | value_aggregates
        native_aggregates = [agg for agg in aggregates if agg not in computed_aggregates]
        if 'id:recordset' not in native_aggregates:
            native_aggregates.append('id:recordset')
        sort_aggregate = self._dvz_valuation_sort_aggregate(order, value_aggregates)
        sort_value = bool(sort_aggregate)
        if order and any(re.search(r'\b'+re.escape(a.split(':')[0])+r'\b', order)
                         for a in SUM_AGGREGATES) and not sort_value:
            raise UserError(_('Sort valuation groups by one valuation column or by their group name.'))
        if order and currency_aggregates and re.search(r'\bcompany_currency_id\b', order):
            raise UserError(_('Sort valuation groups by a valuation column or their group name, not the technical currency field.'))
        raw = super()._read_group(
            domain, groupby, native_aggregates, offset=0 if sort_value else offset,
            limit=None if sort_value else limit, order=None if sort_value else order)
        idx = len(groupby) + native_aggregates.index('id:recordset')
        product_ids = list(dict.fromkeys(i for row in raw for i in row[idx].ids))
        read_fields = [agg.split(':', 1)[0] for agg in sorted(value_aggregates)] + (
            [CURRENCY_FIELD] if currency_aggregates else [])
        product_values = {}
        for start in range(0, len(product_ids), 500):
            batch = self.browse(product_ids[start:start + 500])
            # load=None gives raw many2one IDs. Preserve the original
            # company/date/warehouse context and existing access checks.
            product_values.update({p['id']: p for p in batch.read(read_fields, load=None)})
        result = []
        for row in raw:
            group_values = row[:len(groupby)]
            native_values = dict(zip(native_aggregates, row[len(groupby):]))
            ids = row[idx].ids
            for aggregate in value_aggregates:
                field_name = aggregate.split(':', 1)[0]
                native_values[aggregate] = sum(product_values[i][field_name] or 0.0 for i in ids)
            if currency_aggregates:
                # Mirror native _read_group return types. In particular,
                # array_agg_distinct MUST be a list of raw IDs (not a currency
                # recordset or displayed name) for the web monetary widget.
                currency_ids = [product_values[i][CURRENCY_FIELD] for i in ids]
                currency_ids = [value[0] if isinstance(value, (tuple, list)) else value
                                for value in currency_ids]
                distinct_ids = sorted(set(currency_ids), key=lambda v: (v is None, v or 0))
                for aggregate in currency_aggregates:
                    operation = aggregate.split(':', 1)[1]
                    if operation == 'array_agg_distinct':
                        value = distinct_ids
                    elif operation == 'array_agg':
                        value = currency_ids
                    elif operation == 'recordset':
                        value = self.env['res.currency'].browse([i for i in distinct_ids if i])
                    elif operation == 'count':
                        value = sum(bool(i) for i in currency_ids)
                    else:  # count_distinct
                        value = sum(bool(i) for i in distinct_ids)
                    native_values[aggregate] = value
            result.append(tuple(group_values) + tuple(native_values[a] for a in aggregates))
        if sort_value:
            value_idx = len(groupby) + aggregates.index(sort_aggregate)
            result.sort(key=lambda row: row[value_idx], reverse='desc' in order.lower())
            return result[offset:None if limit is None else offset + limit]
        return result

    @api.model
    def _dvz_valuation_sort_aggregate(self, order, aggregates):
        if not order:
            return None
        for aggregate in aggregates:
            field_name = aggregate.split(':', 1)[0]
            if re.fullmatch(r'\s*'+re.escape(field_name)+r'(?::sum)?(?:\s+(?:ASC|DESC))?\s*',
                            order, flags=re.I):
                return aggregate
        return None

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
        sort_aggregate = self._dvz_valuation_sort_aggregate(order, SUM_AGGREGATES.intersection(aggregates))
        if sort_aggregate:
            result.sort(key=lambda row: row[len(groupby) + aggregates.index(sort_aggregate)],
                        reverse='desc' in order.lower())
        else:
            result.sort(key=group_label,
                        reverse=bool(order and re.fullmatch(
                            r'\s*'+METHOD_FIELD+r'\s+DESC\s*', order, flags=re.I)))
        return result[offset:None if limit is None else offset + limit]
