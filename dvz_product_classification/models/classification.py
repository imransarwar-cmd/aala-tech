from odoo import api, fields, models
from odoo.exceptions import ValidationError

class Department(models.Model):
    _name = 'dvz.product.department'
    _description = 'Product Department'
    _order = 'name'
    name = fields.Char(required=True, index=True)
    active = fields.Boolean(default=True)

class System(models.Model):
    _name = 'dvz.product.system'
    _description = 'Product System'
    _order = 'name'
    name = fields.Char(required=True, index=True)
    department_id = fields.Many2one('dvz.product.department', required=True, ondelete='restrict', index=True)
    active = fields.Boolean(default=True)

class Brand(models.Model):
    _name = 'dvz.product.brand'
    _description = 'Product Brand'
    _order = 'name'
    name = fields.Char(required=True, index=True)
    active = fields.Boolean(default=True)

class ProductTemplate(models.Model):
    _inherit = 'product.template'
    dvz_product_department_id = fields.Many2one('dvz.product.department', string='Department', ondelete='restrict', index=True)
    dvz_product_system_id = fields.Many2one('dvz.product.system', string='System', ondelete='restrict', index=True, domain="[('department_id', '=', dvz_product_department_id)]")
    dvz_product_brand_id = fields.Many2one('dvz.product.brand', string='Brand', ondelete='restrict', index=True)

    @api.onchange('dvz_product_department_id')
    def _onchange_dvz_department(self):
        if self.dvz_product_system_id.department_id != self.dvz_product_department_id:
            self.dvz_product_system_id = False

    @api.constrains('dvz_product_department_id', 'dvz_product_system_id')
    def _check_dvz_system(self):
        for rec in self:
            if rec.dvz_product_system_id and rec.dvz_product_system_id.department_id != rec.dvz_product_department_id:
                raise ValidationError('Product system must belong to the selected department.')

class ProductProduct(models.Model):
    _inherit = 'product.product'
    dvz_product_department_id = fields.Many2one(related='product_tmpl_id.dvz_product_department_id', store=True, readonly=True, index=True)
    dvz_product_system_id = fields.Many2one(related='product_tmpl_id.dvz_product_system_id', store=True, readonly=True, index=True)
    dvz_product_brand_id = fields.Many2one(related='product_tmpl_id.dvz_product_brand_id', store=True, readonly=True, index=True)
