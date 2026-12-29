from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval


class TestStockFilter(TransactionCase):
    def test_stock_default(self):
        action = self.env['ir.actions.act_window'].search([
            ('path', '=', 'stock-report'), ('res_model', '=', 'product.product')
        ])
        action.ensure_one()
        data = action._get_action_dict()
        self.assertEqual(safe_eval(data['context'], {'uid': self.env.uid})['search_default_dvz_ws_nonzero'], 1)
        view = self.env['product.product'].get_view(
            view_id=self.env.ref('stock.product_search_form_view_stock_report').id,
            view_type='search')
        self.assertIn('dvz_ws_nonzero', view['arch'])
