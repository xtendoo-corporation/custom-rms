from odoo import Command
from odoo.tests import TransactionCase


class TestCategoryProductManagerRecompute(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        cls.manager = cls.env['res.users'].create({
            'name': 'Category Manager',
            'login': 'category_manager_recompute',
            'email': 'category-manager-recompute@example.com',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
        })
        cls.other_manager = cls.env['res.users'].create({
            'name': 'Other Category Manager',
            'login': 'other_category_manager_recompute',
            'email': 'other-category-manager-recompute@example.com',
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
        })
        cls.parent = cls.env['product.category'].create({'name': 'PM Parent'})
        cls.child = cls.env['product.category'].create({
            'name': 'PM Child',
            'parent_id': cls.parent.id,
        })
        product = cls.env['product.product'].create({
            'name': 'PM Product',
            'categ_id': cls.child.id,
        })
        partner = cls.env['res.partner'].create({'name': 'PM Customer'})
        cls.order = cls.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
        })

    def test_adding_parent_manager_recomputes_order(self):
        self.assertNotIn(self.manager, self.order.category_product_manager_ids)
        self.parent.write({'product_manager_ids': [Command.link(self.manager.id)]})
        self.assertIn(self.manager, self.order.category_product_manager_ids)

    def test_removing_parent_manager_recomputes_order(self):
        self.parent.write({'product_manager_ids': [Command.link(self.manager.id)]})
        self.assertIn(self.manager, self.order.category_product_manager_ids)
        self.parent.write({'product_manager_ids': [Command.unlink(self.manager.id)]})
        self.assertNotIn(self.manager, self.order.category_product_manager_ids)

    def test_changing_parent_recomputes_order(self):
        self.parent.write({'product_manager_ids': [Command.link(self.manager.id)]})
        other_parent = self.env['product.category'].create({
            'name': 'Other PM Parent',
            'product_manager_ids': [Command.link(self.other_manager.id)],
        })
        self.assertIn(self.manager, self.order.category_product_manager_ids)
        self.child.write({'parent_id': other_parent.id})
        self.assertNotIn(self.manager, self.order.category_product_manager_ids)
        self.assertIn(self.other_manager, self.order.category_product_manager_ids)
