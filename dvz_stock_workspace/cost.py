from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare, float_round
from .average import weighted_costs


class WorkspaceProductCost(models.Model):
    _inherit = 'product.product'

    dvz_description = fields.Char(string='Descriptions', compute='_dvz_product_description')
    dvz_po_average = fields.Float(
        string='Avg. Cost', digits='Product Price', compute='_dvz_average',
        groups='purchase.group_purchase_user,stock.group_stock_user',
        help='Current company, all time. Quantity-weighted, tax-exclusive cost of fully received PO lines per stock unit. Check the cost basis before updating.')
    dvz_po_basis = fields.Char(string='Cost Basis', compute='_dvz_average',
                               groups='purchase.group_purchase_user,stock.group_stock_user')

    @api.depends('name', 'product_template_attribute_value_ids')
    @api.depends_context('lang')
    def _dvz_product_description(self):
        for product in self:
            variant = product.product_template_attribute_value_ids._get_combination_name()
            product.dvz_description = '%s (%s)' % (product.name, variant) if variant else product.name

    def _dvz_purchase_costs(self):
        company = self.env.company
        lines = self.env['purchase.order.line'].search([
            ('order_id.company_id', '=', company.id), ('order_id.state', '=', 'purchase'),
            ('display_type', '=', False), ('is_downpayment', '=', False),
            ('product_id', 'in', self.ids), ('product_qty', '>', 0), ('qty_received', '>', 0)])
        def values():
            for line in lines:
                product = line.product_id
                rate = 1.0 if line.order_id.currency_id == company.currency_id else line.order_id.currency_rate
                units = line.product_uom_id._compute_quantity(
                    line.qty_received, product.uom_id, round=False) if line.product_uom_id else 0.
                yield (product.id, line.product_qty, line.qty_received, line.price_subtotal, rate, units)
        return weighted_costs(values())

    @api.depends_context('company', 'uid')
    def _dvz_average(self):
        allowed = all(self.env[m].has_access('read') for m in ('purchase.order', 'purchase.order.line'))
        costs = self._dvz_purchase_costs() if allowed else {}
        for product in self:
            product.dvz_po_average = costs.get(product.id, 0.)
            product.dvz_po_basis = (self.env.company.currency_id.name if product.id in costs else
                                    _('No eligible PO') if allowed else _('Purchase access required'))

    def action_dvz_apply_po_average(self):
        if not all(self.env.user.has_group(g) for g in (
                'stock.group_stock_manager', 'purchase.group_purchase_manager')):
            raise AccessError(_('Inventory and Purchase manager access is required.'))
        if not self or self.env.context.get('to_date'):
            raise UserError(_('Select products in the current stock report.'))
        self.check_access('write')
        company = self.env.company
        products = self.with_context({}, allowed_company_ids=[company.id], lang=self.env.lang)
        costs = products._dvz_purchase_costs()
        precision = self.env['decimal.precision'].precision_get('Product Price')
        updated = 0
        for product in products:
            if (product.company_id and product.company_id != company) or not product.is_storable:
                continue
            if product.cost_method == 'fifo' or product.lot_valuated:
                continue
            amount = float_round(costs.get(product.id, 0.), precision_digits=precision)
            if amount > 0 and float_compare(amount, product.standard_price, precision_digits=precision):
                product.write({'standard_price': amount})
                updated += 1
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': _('Product cost update'),
            'message': _('Updated %(count)s. Unchanged or ineligible %(other)s.',
                         count=updated, other=len(products)-updated),
            'type': 'success' if updated else 'info',
            'next': {'type': 'ir.actions.client', 'tag': 'reload'}}}


class WorkspaceTemplateCost(models.Model):
    _inherit = 'product.template'

    dvz_po_average = fields.Float(string='Avg. Cost', digits='Product Price',
                                  compute='_dvz_template_average', groups='purchase.group_purchase_user,stock.group_stock_user')
    dvz_po_basis = fields.Char(string='Cost Basis', compute='_dvz_template_average',
                               groups='purchase.group_purchase_user,stock.group_stock_user')

    @api.depends_context('company', 'uid')
    @api.depends('product_variant_ids')
    def _dvz_template_average(self):
        for template in self:
            variants = template.product_variant_ids
            template.dvz_po_average = variants.dvz_po_average if len(variants) == 1 else 0.
            template.dvz_po_basis = variants.dvz_po_basis if len(variants) == 1 else _('See individual variants')
