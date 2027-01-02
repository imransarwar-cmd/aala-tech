"""Report action scoped to this addon; never modify the normal Stock action."""
from odoo import models
from odoo.tools.safe_eval import safe_eval

from .configuration import GROUP_FIELDS

METHOD_FILTER = {
    'standard': 'dvz_valuation_standard',
    'average': 'dvz_valuation_average',
    'fifo': 'dvz_valuation_fifo',
}


def valuation_report_context(context, company, method, group):
    context = dict(context or {})
    context['dvz_stock_valuation_report'] = True
    # Native value is in one company currency. Avoid mixing companies.
    context['allowed_company_ids'] = [company.id]
    for name in METHOD_FILTER.values():
        context.pop('search_default_' + name, None)
    if method in METHOD_FILTER:
        context['search_default_' + METHOD_FILTER[method]] = 1
    context.pop('group_by', None)
    if GROUP_FIELDS.get(group):
        context['group_by'] = GROUP_FIELDS[group]
    return context


class StockValuationAction(models.Model):
    _inherit = 'ir.actions.act_window'

    def _get_action_dict(self):
        result = super()._get_action_dict()
        action = self.env.ref('dvz_stock_valuation.stock_valuation_report_action',
                              raise_if_not_found=False)
        if not action or self.id != action.id:
            return result
        context = result.get('context') or {}
        if isinstance(context, str):
            context = safe_eval(context, {'uid': self.env.uid, 'context': dict(self.env.context)})
        company = self.env.company
        # This reporting menu is limited to inventory managers. Do not read
        # restricted company preferences for other users, even with a stale URL.
        manager = self.env.user.has_group('stock.group_stock_manager')
        result['context'] = valuation_report_context(
            context, company,
            company.dvz_valuation_report_method if manager else 'all',
            company.dvz_valuation_report_group if manager else 'none')
        return result
