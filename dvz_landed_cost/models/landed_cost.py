from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .calculation import summarize


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    average_cost_line_ids = fields.One2many('landed.cost.average.line', 'cost_id', string='Average Landed Costs', readonly=True, copy=False)
    average_cost_signature = fields.Char(copy=False, readonly=True)
    average_cost_outdated = fields.Boolean(compute='_compute_average_cost_outdated')

    def _average_signature(self):
        import hashlib
        self.ensure_one()
        data = (sorted(self.picking_ids.ids), self.company_id.id, sorted((l.id, l.product_id.id, l.price_unit, l.split_method) for l in self.cost_lines), sorted((l.id, l.move_id.id, l.product_id.id, l.quantity, l.former_cost, l.additional_landed_cost) for l in self.valuation_adjustment_lines))
        return hashlib.sha256(repr(data).encode()).hexdigest()

    @api.depends('picking_ids', 'company_id', 'cost_lines.product_id', 'cost_lines.price_unit', 'cost_lines.split_method', 'valuation_adjustment_lines.move_id', 'valuation_adjustment_lines.product_id', 'valuation_adjustment_lines.quantity', 'valuation_adjustment_lines.former_cost', 'valuation_adjustment_lines.additional_landed_cost', 'average_cost_signature')
    def _compute_average_cost_outdated(self):
        for cost in self:
            cost.average_cost_outdated = cost.average_cost_signature != cost._average_signature()

    def action_compute_average(self):
        for cost in self:
            cost.check_access('write')
            if cost.state == 'cancel':
                raise UserError(_('Cancelled landed costs cannot be computed.'))
            if cost.state == 'draft':
                if not cost.picking_ids or not cost.cost_lines:
                    raise UserError(_('Select transfers and enter additional costs first.'))
                cost.compute_landed_cost()
            if not cost.valuation_adjustment_lines:
                raise UserError(_('No valuation adjustments are available.'))
            cost._refresh_average_lines()
        return True

    def _refresh_average_lines(self):
        for cost in self:
            rows = []
            for line in cost.valuation_adjustment_lines:
                if not line.move_id or not line.product_id:
                    raise UserError(_('An adjustment is missing its stock move or product.'))
                rows.append((line.product_id.id, line.move_id.id, line.quantity, line.former_cost, line.additional_landed_cost))
            try:
                totals = summarize(rows)
            except ValueError as exc:
                raise UserError(str(exc)) from exc
            commands = [fields.Command.clear()]
            for product_id, (qty, base, extra) in sorted(totals.items()):
                commands.append(fields.Command.create({'product_id': product_id, 'costing_method': cost.env['product.product'].browse(product_id).with_company(cost.company_id).cost_method, 'quantity': qty, 'original_value': base, 'additional_cost': extra}))
            cost.write({'average_cost_line_ids': commands, 'average_cost_signature': cost._average_signature()})

    def button_validate(self):
        result = super().button_validate()
        self.filtered(lambda c: c.state == 'done' and c.valuation_adjustment_lines)._refresh_average_lines()
        return result


class LandedCostAverageLine(models.Model):
    _name = 'landed.cost.average.line'
    _description = 'Product Average Landed Cost'
    _order = 'product_id, id'
    _check_company_auto = True

    cost_id = fields.Many2one('stock.landed.cost', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='cost_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='cost_id.currency_id')
    product_id = fields.Many2one('product.product', required=True, check_company=True)
    costing_method = fields.Selection([('standard', 'Standard Price'), ('average', 'Average Cost (AVCO)'), ('fifo', 'First In First Out (FIFO)')], readonly=True, help='Native product costing method at the time the document summary was generated.')
    uom_id = fields.Many2one(related='product_id.uom_id')
    quantity = fields.Float(digits=0, help='Total transferred quantity, counted once per stock move, in the product unit of measure.')
    original_value = fields.Monetary(help='Original valuation of the selected moves, counted once per move.')
    additional_cost = fields.Monetary(help='Sum of all additional landed costs allocated to the product in this document.')
    final_value = fields.Monetary(compute='_compute_values', store=True, help='Original value plus allocated additional costs.')
    original_unit_cost = fields.Float(compute='_compute_values', digits='Product Price', help='Original value divided by transferred quantity.')
    extra_unit_cost = fields.Float(compute='_compute_values', digits='Product Price', help='Additional landed costs divided by transferred quantity.')
    average_unit_cost = fields.Float(string='Average Landed Cost', compute='_compute_values', digits='Product Price', help='Final value divided by transferred quantity; not the company-wide inventory AVCO.')

    @api.depends('quantity', 'original_value', 'additional_cost')
    def _compute_values(self):
        for line in self:
            line.final_value = line.original_value + line.additional_cost
            line.original_unit_cost = line.original_value / line.quantity if line.quantity else 0.0
            line.extra_unit_cost = line.additional_cost / line.quantity if line.quantity else 0.0
            line.average_unit_cost = line.final_value / line.quantity if line.quantity else 0.0
