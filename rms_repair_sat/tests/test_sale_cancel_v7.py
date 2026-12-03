from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError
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

    def _stored_order(self):
        product = self.env['product.product'].create({
            'name': 'Equipo con nº de serie', 'is_storable': True, 'tracking': 'serial', 'list_price': 900})
        return self.env['sale.order'].with_user(self.salesman).create({
            'partner_id': self.customer.id, 'user_id': self.salesman.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})]})

    def test_salesman_cancels_quotation_with_serial_product(self):
        """Caso real del sandbox: presupuesto con producto almacenable con nº de serie."""
        order = self._stored_order()
        order.with_user(self.salesman).action_cancel()
        self.assertEqual(order.state, 'cancel')

    def test_salesman_cancels_confirmed_order_with_serial_product(self):
        order = self._stored_order()
        order.action_confirm()
        order.with_user(self.salesman).action_cancel()
        self.assertEqual(order.state, 'cancel')

    def test_salesman_write_on_empty_repairs_never_blocks(self):
        """Lo que hace Odoo al cancelar un presupuesto en el sandbox (repair.py,
        action_repair_cancel → self.write({'state': 'cancel'}) sobre un conjunto VACÍO
        y sin sudo): no puede bloquear al comercial."""
        # En una BD de pruebas el usuario puede no contar como comercial del SAT (depende
        # de los grupos «custom.*» de la base real): se fuerza para probar el bloqueo de verdad.
        Repair = type(self.env['repair.order'])
        empty = self.env['repair.order'].with_user(self.salesman)
        with patch.object(Repair, '_rms_readonly_commercial', return_value=True):
            empty.write({'state': 'cancel'})
            empty.unlink()

    def test_sudo_is_never_a_commercial(self):
        """Lo que Odoo hace por dentro con sudo no es un comercial editando."""
        self.assertFalse(self.env['repair.order'].with_user(self.salesman).sudo()._rms_readonly_commercial())

    def test_salesman_still_cannot_edit_a_repair(self):
        if not self.env.ref('custom.comerciales', raise_if_not_found=False):
            self.skipTest('Sin grupo custom.comerciales en esta base')
        product = self.env['product.product'].create({'name': 'Equipo a reparar', 'is_storable': True})
        repair = self.env['repair.order'].create({'partner_id': self.customer.id, 'product_id': product.id})
        with self.assertRaises(AccessError):
            repair.with_user(self.salesman).write({'rms_fault': 'cambio no permitido'})
