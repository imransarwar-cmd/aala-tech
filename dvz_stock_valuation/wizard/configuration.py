from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.safe_eval import safe_eval

from ..models.stock import METHODS
from ..models.configuration import REPORT_METHODS, REPORT_GROUPS, GROUP_FIELDS

METHOD_FILTER = {
    'standard': 'dvz_valuation_standard',
    'average': 'dvz_valuation_average',
    'fifo': 'dvz_valuation_fifo',
}


class StockValuationConfiguration(models.TransientModel):
    _name = 'dvz.stock.valuation.configuration'
    _description = 'Stock Valuation Configuration'

    company_id = fields.Many2one('res.company', required=True, readonly=True,
                                  default=lambda self: self.env.company)
    company_cost_method = fields.Selection(
        METHODS, string='Company Costing Method', required=True,
        default=lambda self: self.env.company.cost_method,
        help='Native company default. Product category overrides take precedence. '
             'Only Apply Costing Method changes the actual native company setting.')
    can_change_cost_method = fields.Boolean(compute='_compute_can_change_cost_method')
    report_method = fields.Selection(
        REPORT_METHODS, string='Costing Method', required=True,
        default=lambda self: self.env.company.dvz_valuation_report_method or 'all',
        help='Filter by the effective Odoo costing method. Does not change actual valuation.')
    report_group = fields.Selection(
        REPORT_GROUPS, string='Group By', required=True,
        default=lambda self: self.env.company.dvz_valuation_report_group or 'department_system_brand')

    @api.depends_context('uid', 'company')
    def _compute_can_change_cost_method(self):
        permitted = self.env.user.has_group('base.group_system') and self.env.company.has_access('write')
        for record in self:
            record.can_change_cost_method = permitted

    def _check_company(self):
        self.ensure_one()
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Inventory manager access is required.'))
        # The readonly field cannot be trusted as an authorization boundary.
        if self.company_id != self.env.company or self.company_id not in self.env.companies:
            raise AccessError(_('Open this configuration in the selected company.'))
        return self.company_id

    def action_save_report_defaults(self):
        company = self._check_company()
        # Only these harmless report preferences may be written by a stock
        # manager. No accounting fields, product costs or valuation records are written.
        company.sudo().write({
            'dvz_valuation_report_method': self.report_method,
            'dvz_valuation_report_group': self.report_group,
        })
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Stock Valuation'), 'message': _('Report defaults saved.'),
                       'type': 'success', 'sticky': False},
        }

    def action_apply_costing_method(self):
        company = self._check_company()
        if not self.env.user.has_group('base.group_system') or not company.has_access('write'):
            raise AccessError(_('Only a settings administrator with company write access may change the native costing method.'))
        if not self.company_cost_method:
            raise UserError(_('Select a costing method.'))
        # Intentionally use the native ORM, never sudo and never update
        # standard_price, category overrides, stock moves or accounting records ourselves.
        if company.cost_method != self.company_cost_method:
            company.write({'cost_method': self.company_cost_method})
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'title': _('Stock Valuation'), 'message': _('Native company costing method saved.'),
                       'type': 'success', 'sticky': False},
        }

    def action_open_product_categories(self):
        company = self._check_company()
        # Native product category action; no Landed Cost addon required.
        action = self.env.ref('product.product_category_action_form', raise_if_not_found=False)
        if action and action._name == 'ir.actions.act_window' and action.res_model == 'product.category':
            result = action._get_action_dict()
        else:
            result = {
                'type': 'ir.actions.act_window', 'name': _('Product Categories'),
                'res_model': 'product.category', 'view_mode': 'list,form',
                'views': [(False, 'list'), (False, 'form')], 'target': 'current',
            }
        result['context'] = dict(self._native_context(result.get('context')), allowed_company_ids=[company.id])
        return result

    def _native_context(self, context):
        if isinstance(context, dict):
            return dict(context)
        if not context:
            return {}
        try:
            result = safe_eval(context, {'uid': self.env.uid, 'context': dict(self.env.context)})
            return result if isinstance(result, dict) else {}
        except (ValueError, SyntaxError, NameError, TypeError):
            return {}

    def action_open_stock(self):
        company = self._check_company()
        stock_view = self.env.ref('stock.product_product_stock_tree')
        search_view = self.env.ref('stock.product_search_form_view_stock_report')
        # Preserve Odoo's real report action when it is a window action; the
        # fallback still uses the same native Stock list/search and product form.
        root = self.env.ref('stock.menu_warehouse_report')
        native = self.env['ir.actions.act_window']
        for menu in root.child_id:
            action = menu.action
            if (action and action._name == 'ir.actions.act_window'
                    and action.res_model == 'product.product'
                    and (action.view_id == stock_view or action.search_view_id == search_view
                         or (stock_view.id, 'list') in action.views)):
                native = action
                break
        if native:
            result = native._get_action_dict()
        else:
            result = {
                'type': 'ir.actions.act_window', 'name': _('Stock'),
                'res_model': 'product.product', 'view_mode': 'list,form',
                'views': [(stock_view.id, 'list'), (False, 'form')],
                'search_view_id': (search_view.id, search_view.display_name),
                'domain': [('is_storable', '=', True)],
                'target': 'current',
            }
        context = self._native_context(result.get('context'))
        context['allowed_company_ids'] = [company.id]
        # Only select a visible native search filter. Opening the normal Stock
        # menu is never globally restricted by these optional report defaults.
        for name in METHOD_FILTER.values():
            context.pop('search_default_' + name, None)
        if self.report_method in METHOD_FILTER:
            context['search_default_' + METHOD_FILTER[self.report_method]] = 1
        context.pop('group_by', None)
        if GROUP_FIELDS[self.report_group]:
            context['group_by'] = GROUP_FIELDS[self.report_group]
        result['context'] = context
        return result
