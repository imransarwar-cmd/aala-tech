"""Build the context for the explicit configuration Open Stock Valuation button."""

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

