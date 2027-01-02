from odoo import fields, models
from .stock import METHODS

REPORT_METHODS = [('all', 'All Costing Methods'), *METHODS]
REPORT_GROUPS = [
    ('none', 'None'),
    ('department', 'Department'),
    ('system', 'System'),
    ('brand', 'Brand'),
    ('category', 'Product Category'),
    ('method', 'Costing Method'),
    ('department_system_brand', 'Department > System > Brand'),
]
GROUP_FIELDS = {
    'none': [],
    'department': ['dvz_product_department_id'],
    'system': ['dvz_product_system_id'],
    'brand': ['dvz_product_brand_id'],
    'category': ['categ_id'],
    'method': ['dvz_stock_cost_method'],
    'department_system_brand': ['dvz_product_department_id', 'dvz_product_system_id', 'dvz_product_brand_id'],
}


class ResCompany(models.Model):
    _inherit = 'res.company'

    dvz_valuation_report_method = fields.Selection(
        REPORT_METHODS, default='all', required=True,
        string='Stock Valuation Report Method',
        groups='stock.group_stock_manager',
        help='Default report filter only. Does not change any costing method or inventory value.')
    dvz_valuation_report_group = fields.Selection(
        REPORT_GROUPS, default='department_system_brand', required=True,
        string='Stock Valuation Report Group By',
        groups='stock.group_stock_manager',
        help='Default grouping when opening the report from Stock Valuation configuration.')
