from odoo import models


class StockReportAction(models.Model):
    _inherit = 'ir.actions.act_window'

    def _get_action_dict(self):
        action = super()._get_action_dict()
        if action.get('res_model') != 'product.product' or action.get('path') != 'stock-report':
            return action
        # Preserve other defaults and expressions evaluated by the web client.
        ctx = (action.get('context') or '{}').strip()
        key = 'search_default_dvz_ws_nonzero'
        if ctx.startswith('{') and ctx.endswith('}') and key not in ctx:
            action = dict(action, context="{'%s': 1, " % key + ctx[1:])
        return action
