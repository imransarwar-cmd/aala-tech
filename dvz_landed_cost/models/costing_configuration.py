from odoo import api, models, _
from odoo.exceptions import AccessError


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model
    def action_landed_inventory_valuation(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Inventory administrator access is required.'))
        company = self.env.company
        return {
            'type': 'ir.actions.act_window',
            'name': _('Inventory Cost Valuation — %s', company.display_name),
            'res_model': 'product.product',
            'view_mode': 'list',
            'views': [(self.env.ref('dvz_landed_cost.inventory_cost_valuation_list').id, 'list')],
            'domain': [('is_storable', '=', True), ('company_id', 'in', [False, company.id])],
            'context': {'allowed_company_ids': [company.id]},
            'target': 'current',
        }
