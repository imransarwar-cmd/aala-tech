"""Users save only a column selection. No sales data is stored in templates."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .column_export import COLUMN_KEYS


class SalesExportTemplate(models.Model):
    _name = 'dvz.pdc.export.template'
    _description = 'All SO Lines Excel Template'
    _order = 'name, id'

    name = fields.Char(string='Template name', required=True, size=100)
    user_id = fields.Many2one('res.users', required=True, default=lambda self: self.env.user,
                              readonly=True, index=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company,
                                 readonly=True, index=True, ondelete='cascade')
    _unique_template_name = models.Constraint(
        'UNIQUE(user_id, company_id, name)', 'You already have a template with that name for this company.')
    col_row_number = fields.Boolean(string='No.')
    col_order_ref = fields.Boolean(string='Sales Order')
    col_order_position = fields.Boolean(string='SO Line No.')
    col_date = fields.Boolean(string='Date')
    col_category = fields.Boolean(string='Category')
    col_dvz_product_code = fields.Boolean(string='Product Code')
    col_dvz_product_description = fields.Boolean(string='Product Description')
    col_product_name = fields.Boolean(string='Description')
    col_order_description = fields.Boolean(string='SO Description')
    col_report_so_ordered_qty = fields.Boolean(string='Sale Order Qty')
    col_report_so_delivered_qty = fields.Boolean(string='SO Delivered Qty')
    col_report_so_to_deliver_qty = fields.Boolean(string='SO Qty to be delivered')
    col_report_po_ordered_qty = fields.Boolean(string='Purchase Order Qty')
    col_report_po_received_qty = fields.Boolean(string='PO Received Qty')
    col_report_po_to_receive_qty = fields.Boolean(string='PO Qty to be Received')
    col_report_qty_to_order = fields.Boolean(string='Qty to be Ordered')
    col_report_stock_qty = fields.Boolean(string='Qty Released/Used from Stock')
    col_report_unit_cost = fields.Boolean(string='Unit Cost In SAR')
    col_report_po_ordered_amount = fields.Boolean(string='Total Cost In SAR (Purchased)')
    col_report_so_delivered_amount = fields.Boolean(string='Material Cost In SAR (Delivered)')
    col_report_stock_amount = fields.Boolean(string='Released/Used Stock Cost In SAR')
    col_report_warning = fields.Boolean(string='Remarks')
    col_uom_id = fields.Boolean(string='UoM')
    col_quantity = fields.Boolean(string='Accounting Qty')
    col_allocated_cost = fields.Boolean(string='Allocated Cost')
    col_direct_cost = fields.Boolean(string='Direct cost')
    col_indirect_cost = fields.Boolean(string='Indirect cost')
    col_partner_ids = fields.Boolean(string='Suppliers')
    col_report_purchase_ids = fields.Boolean(string='POs')
    col_move_ids = fields.Boolean(string='Bills / Journals')
    col_amount = fields.Boolean(string='Overall Cost In SAR')
    col_source_count = fields.Boolean(string='Source entries')
    col_analytic_refs = fields.Boolean(string='Analytic source IDs')
    col_quantity_warning = fields.Boolean(string='Quantity notes')
    col_purchase_refs = fields.Boolean(string='PO line IDs')
    col_journal_refs = fields.Boolean(string='Journal item IDs')
    col_po_full_ordered_qty = fields.Boolean(string='Full PO Qty')
    col_po_full_received_qty = fields.Boolean(string='Full Received Qty')
    col_delivery_refs = fields.Boolean(string='SO Lines')
    col_receipt_stock_qty = fields.Boolean(string='Stock Qty')
    col_po_received_amount = fields.Boolean(string='Receipt Amount')
    col_description = fields.Boolean(string='Source Description')
    col_expense_account_id = fields.Boolean(string='Expense Account (no product)')

    @api.model_create_multi
    def create(self, vals_list):
        clean = []
        for vals in vals_list:
            company_id = vals.get('company_id') or self.env.context.get('default_company_id') or self.env.company.id
            if company_id not in self.env.companies.ids:
                raise AccessError(_('Choose a company you can access.'))
            clean.append(dict(vals, user_id=self.env.uid, company_id=company_id,
                              name=(vals.get('name') or '').strip()))
        return super().create(clean)

    def write(self, values):
        if 'user_id' in values or 'company_id' in values:
            raise AccessError(_('Template ownership and company cannot change.'))
        if 'name' in values:
            values = dict(values, name=(values['name'] or '').strip())
        return super().write(values)

    def _column_keys(self):
        self.ensure_one()
        return [key for key in COLUMN_KEYS if self['col_' + key]]

    @api.constrains('name', *('col_' + key for key in COLUMN_KEYS))
    def _validate_columns(self):
        for template in self:
            if not (template.name or '').strip():
                raise ValidationError(_('Enter a template name.'))
            if not template._column_keys():
                raise ValidationError(_('Select at least one Excel column.'))

    def _for_report(self, wizard):
        self.ensure_one()
        wizard.ensure_one()
        self.check_access('read')
        if (self.user_id != self.env.user or self.company_id != wizard.company_id
                or wizard.company_id not in self.env.companies):
            raise AccessError(_('Choose one of your templates for this company.'))
        keys = self._column_keys()
        if not keys:
            raise UserError(_('Select at least one Excel column.'))
        return keys

    def action_save_and_use(self):
        self.ensure_one()
        wizard_id = self.env.context.get('dvz_pdc_wizard_id')
        if wizard_id:
            wizard = self.env['dvz.delivery.cost.summary'].browse(wizard_id).exists()
            if not wizard:
                raise UserError(_('Reopen Project Costing and select the saved template.'))
            wizard.check_access('write')
            self._for_report(wizard)
            wizard.write({'dvz_pdc_template_id': self.id})
        return {'type': 'ir.actions.act_window_close'}
