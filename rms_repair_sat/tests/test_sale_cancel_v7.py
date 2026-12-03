from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSaleCancelByCommercial(TransactionCase):
    """Odoo llama a action_repair_cancel con un conjunto vacío (y sudo) al cancelar
    cualquier presupuesto: los permisos del SAT no deben impedírselo a un comercial."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = ['base.group_user', 'sales_team.group_sale_salesman']
        if cls.env.ref('custom.comerciales', raise_if_not_found=False):
            groups.append('custom.comerciales')
        cls.salesman = new_test_user(cls.env, login='sat_v7_comercial_cancela', groups=','.join(groups))
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente del comercial', 'user_id': cls.salesman.id})
        cls.service = cls.env['product.product'].create({'name': 'Servicio de prueba', 'type': 'service', 'list_price': 50})

    def _order(self):
        return self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': self.customer.id, 'user_id': self.salesman.id,
            'order_line': [Command.create({'product_id': self.service.id, 'product_uom_qty': 1})]})

    def test_salesman_cancels_own_draft_quotation(self):
        order = self._order()
        self.assertFalse(self.salesman.has_group('rms_repair_sat.group_sat_technician'))
        order.with_user(self.salesman).action_cancel()
        self.assertEqual(order.state, 'cancel')

    def test_salesman_changes_quantity_of_own_quotation(self):
        order = self._order()
        order.order_line.with_user(self.salesman).write({'product_uom_qty': 3})
        self.assertEqual(order.order_line.product_uom_qty, 3)

    def test_empty_recordset_never_blocks(self):
        empty = self.env['repair.order'].with_user(self.salesman)
        empty.action_repair_cancel()
        empty.action_repair_cancel_draft()
