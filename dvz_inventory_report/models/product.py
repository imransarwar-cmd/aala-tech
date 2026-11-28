from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

class ProductBrand(models.Model):
    _name = 'inventory.product.brand'
    _description = 'Product Brand'
    _order = 'name'
    name = fields.Char(required=True, help='Manufacturer or commercial brand of the product.')
    active = fields.Boolean(default=True, help='Archive a brand without deleting its product links.')

class ProductTemplate(models.Model):
    _inherit = 'product.template'
    department_id = fields.Many2one('division.master', string='Department', tracking=True, ondelete='restrict', help='Existing company division responsible for this product.')
    system_id = fields.Many2one('system.master', string='System', tracking=True, ondelete='restrict', domain="[('division', '=', department_id), ('division', '!=', False)]", help='System belonging to the selected department.')
    brand_id = fields.Many2one('inventory.product.brand', string='Brand', tracking=True, ondelete='restrict', help='Manufacturer brand, independent of the accounting product category.')

    @api.onchange('department_id')
    def _onchange_inventory_department(self):
        if self.system_id and self.system_id.division != self.department_id:
            self.system_id = False

    @api.constrains('department_id', 'system_id')
    def _check_inventory_system(self):
        for rec in self:
            if rec.system_id and (not rec.department_id or rec.system_id.division != rec.department_id):
                raise ValidationError(_('The system must belong to the selected department.'))


class ProductProduct(models.Model):
    _inherit = 'product.product'

    inventory_reserved_qty = fields.Float(string='Reserved Qty', compute='_compute_inventory_reserved_qty', digits='Product Unit', help='On Hand minus Free to Use, using the standard Stock report quantity context.')

    @api.depends('qty_available', 'free_qty')
    @api.depends_context('company', 'location', 'warehouse_id', 'to_date')
    def _compute_inventory_reserved_qty(self):
        for product in self:
            product.inventory_reserved_qty = product.qty_available - product.free_qty

    @api.onchange('department_id')
    def _onchange_stock_report_department(self):
        if self.system_id and self.system_id.division != self.department_id:
            self.system_id = False

    def action_inventory_classified_export(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Inventory Report'),
            'res_model': 'dvz.inventory.report.wizard', 'view_mode': 'form',
            'target': 'new', 'context': dict(self.env.context,
                default_product_scope='selected', default_product_ids=[(6, 0, self.ids)], default_use_stock_filters=False),
        }
