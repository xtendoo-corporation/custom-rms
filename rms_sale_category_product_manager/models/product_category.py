# -*- coding: utf-8 -*-

from odoo import fields, models


class ProductCategory(models.Model):
    _inherit = 'product.category'

    product_manager_ids = fields.Many2many(
        comodel_name='res.users',
        relation='product_category_product_manager_rel',
        column1='category_id',
        column2='user_id',
        string='Product Managers',
        help='Users automatically added as followers of quotations containing products from this category.',
    )

    def write(self, vals):
        result = super().write(vals)
        if 'product_manager_ids' in vals or 'parent_id' in vals:
            orders = self.env['sale.order'].sudo().search([
                ('order_line.product_id.categ_id', 'child_of', self.ids),
            ])
            orders.env.add_to_compute(
                orders._fields['category_product_manager_ids'], orders
            )
        return result
