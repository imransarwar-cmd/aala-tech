"""Keep the native Inventory at Date wizard, routing its valuation result only."""
from odoo import _, models
from odoo.tools.safe_eval import safe_eval


class StockQuantityHistory(models.TransientModel):
    _inherit = 'stock.quantity.history'

    def open_at_date(self):
        result = super().open_at_date()
        if not self.env.context.get('dvz_stock_valuation_report'):
            return result
        if not isinstance(result, dict) or result.get('res_model') != 'product.product':
            return result
        view = self.env.ref('dvz_stock_valuation.native_stock_valuation_columns')
        search = self.env.ref('dvz_stock_valuation.native_stock_valuation_search')
        context = result.get('context') or {}
        if isinstance(context, str):
            context = safe_eval(context, {'uid': self.env.uid, 'context': dict(self.env.context)})
        # Preserve the native date, filters, domain and all other context keys.
        context = dict(context, dvz_stock_valuation_report=True,
                       allowed_company_ids=[self.env.company.id])
        result = dict(result, name=_('Stock Valuation at Date'), context=context,
                      view_id=view.id, search_view_id=(search.id, search.display_name))
        result['views'] = [(view.id, 'list')] + [
            tuple(item) for item in (result.get('views') or [])
            if item[1] not in ('list', 'tree')]
        if result.get('view_mode') == 'tree':
            result['view_mode'] = 'list'
        return result
