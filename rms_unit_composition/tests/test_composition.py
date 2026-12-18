from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import CompositionCommon


@tagged('post_install', '-at_install')
class TestComposition(CompositionCommon):

    def setUp(self):
        super().setUp()
        self.desk = self._lot(self.p_desk, 'DESK-1', price=100.0)
        self.desk2 = self._lot(self.p_desk, 'DESK-2')

    def test_01_add_declared_and_verified(self):
        declared = self._add(self.desk, self.p_waves, origin='factory')
        self.assertEqual(declared.verification, 'declared')
        self.assertFalse(declared.lot_id)
        verified = self._add(self.desk, self.p_optic, serial='HMA-001')
        self.assertEqual(verified.verification, 'verified')
        self.assertEqual(verified.lot_id.name, 'HMA-001')
        self.assertEqual(len(self.desk.component_inside_ids), 2)
        self.assertEqual(self.desk.composition_summary, 'Waves · HMA')
        self.assertEqual(verified.lot_id.mounted_in_lot_id, self.desk)
        self.assertTrue(self.desk.message_ids.filtered(lambda m: 'Añadida pieza' in (m.body or '')))
        # Con un lote ya existente también queda verificado.
        lot = self._lot(self.p_optic, 'HMA-002')
        comp = self._add(self.desk, self.p_optic, lot=lot)
        self.assertEqual(comp.verification, 'verified')

    def test_02_same_lot_not_active_twice(self):
        lot = self._lot(self.p_waves, 'WAVES-1')
        self._add(self.desk, self.p_waves, lot=lot)
        with self.assertRaisesRegex(ValidationError, 'DESK-1'):
            self._add(self.desk2, self.p_waves, lot=lot)
        with self.assertRaises(ValidationError):  # ni de sí misma
            self.env['rms.unit.component'].create({
                'container_lot_id': self.desk.id, 'product_id': self.p_desk.id,
                'lot_id': self.desk.id})

    def test_03_remove_to_stock_requires_state(self):
        comp = self._add(self.desk, self.p_waves, serial='WAVES-2')
        Wiz = self.env['rms.unit.component.remove.wizard'].with_user(self.manager)
        wiz = Wiz.create({
            'component_id': comp.id, 'destination': 'stock', 'new_state_id': self.state_new.id})
        with self.assertRaisesRegex(UserError, 'no se ha usado nunca'):
            wiz.action_confirm()
        wiz.confirm_unused = True
        wiz.action_confirm()
        self.assertEqual(comp.state, 'removed')
        self.assertTrue(comp.date_to)
        self.assertEqual(comp.lot_id.product_state_id, self.state_new)
        # Sin casilla pero con otro estado sí se puede.
        comp2 = self._add(self.desk, self.p_optic, serial='HMA-9')
        Wiz.create({
            'component_id': comp2.id, 'destination': 'stock',
            'new_state_id': self.state_second.id}).action_confirm()
        self.assertEqual(comp2.lot_id.product_state_id, self.state_second)
        self.assertFalse(self.desk.component_inside_ids)

    def test_04_remove_without_lot_needs_serial(self):
        comp = self._add(self.desk, self.p_waves)  # declarada, sin serie
        wiz = self.env['rms.unit.component.remove.wizard'].with_user(self.manager).create({
            'component_id': comp.id, 'destination': 'stock',
            'new_state_id': self.state_second.id})
        with self.assertRaisesRegex(UserError, 'nº de serie'):
            wiz.action_confirm()
        wiz.serial_name = 'WAVES-NEW'
        wiz.action_confirm()
        self.assertEqual(comp.lot_id.name, 'WAVES-NEW')
        self.assertEqual(comp.lot_id.product_state_id, self.state_second)
        self.assertEqual(comp.state, 'removed')

    def test_05_remove_to_other_unit(self):
        comp = self._add(self.desk, self.p_waves, serial='WAVES-3')
        self.env['rms.unit.component.remove.wizard'].with_user(self.manager).create({
            'component_id': comp.id, 'destination': 'other', 'target_lot_id': self.desk2.id,
            'new_state_id': self.state_second.id}).action_confirm()
        self.assertEqual(comp.state, 'removed')
        new = self.desk2.component_inside_ids
        self.assertEqual(len(new), 1)
        self.assertEqual(new.lot_id, comp.lot_id)
        self.assertEqual((new.origin, new.verification), ('added', 'verified'))
        self.assertEqual(comp.lot_id.mounted_in_lot_id, self.desk2)

    def test_06_unlink_flight_case(self):
        self._add(self.desk, self.p_waves, origin='factory')
        fc = self._add(self.desk, self.p_fc, kind='accompanies', origin='factory')
        self.assertEqual(self.desk.composition_summary, 'Waves · con FC')
        self.env['rms.unit.component.unlink.wizard'].with_user(self.manager).create({
            'component_id': fc.id, 'unlink_charge': 'free', 'note': 'El cliente no lo quiere',
        }).action_confirm()
        self.assertEqual(fc.state, 'unlinked')
        self.assertEqual(fc.unlink_charge, 'free')
        self.assertEqual(self.desk.composition_summary, 'Waves · vino con FC (desvinculado)')
        self.assertTrue(self.desk.came_with_accessory)
        self.assertFalse(self.desk.component_accompany_ids)
        # Volver a vincular.
        self.env['rms.unit.component.relink.wizard'].with_user(self.manager).create({
            'component_id': fc.id}).action_confirm()
        self.assertEqual(self.desk.composition_summary, 'Waves · con FC')
        self.assertEqual(len(self.desk.component_history_ids), 3)

    def _reserve(self, lot):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': lot.product_id.id, 'product_uom_qty': 1})
        self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': lot.id})
        line.product_uom_qty = 1
        return order

    def test_07_lock_on_reserved_unit(self):
        comp = self._add(self.desk, self.p_waves, serial='WAVES-4')
        order = self._reserve(self.desk)
        # Un comercial sin Dirección no puede añadir ni sacar.
        with self.assertRaisesRegex(UserError, order.name):
            self._add(self.desk, self.p_optic, user=self.salesman)
        wiz = self.env['rms.unit.component.remove.wizard'].with_user(self.salesman).create({
            'component_id': comp.id, 'destination': 'stock', 'new_state_id': self.state_second.id})
        self.assertIn(order.name, wiz.lock_reason)
        with self.assertRaisesRegex(UserError, 'Pide a Dirección'):
            wiz.action_confirm()
        # «Solicitar a Dirección» crea una actividad para Dirección.
        wiz.action_request_director()
        activity = self.env['mail.activity'].search([
            ('res_model', '=', 'stock.lot'), ('res_id', '=', self.desk.id),
            ('user_id', '=', self.manager.id)])
        self.assertTrue(activity)
        # Dirección sí puede.
        self.assertTrue(self._add(self.desk, self.p_optic, user=self.manager))
        self.env['rms.unit.component.remove.wizard'].with_user(self.manager).create({
            'component_id': comp.id, 'destination': 'stock',
            'new_state_id': self.state_second.id}).action_confirm()
        self.assertEqual(comp.state, 'removed')
        # Cancelado el presupuesto, el comercial vuelve a poder.
        order.action_cancel()
        self.assertTrue(self._add(self.desk, self.p_waves, user=self.salesman))

    def test_07b_expired_or_released_reservation_does_not_lock(self):
        order = self._reserve(self.desk)
        self.assertIn(order.name, self.desk._composition_lock_reason())  # reserva activa: bloquea
        order.rms_reservation_state = 'expired'  # caducada y liberada por el cron
        self.assertFalse(self.desk._composition_lock_reason())
        self.assertTrue(self._add(self.desk, self.p_waves, user=self.salesman))

    def test_08_company_must_match(self):
        other = self.env['res.company'].create({'name': 'Otra empresa'})
        lot = self.env['stock.lot'].create({
            'name': 'WAVES-X', 'product_id': self.p_waves.id, 'company_id': other.id,
            'product_state_id': self.state_second.id})
        with self.assertRaisesRegex(ValidationError, 'misma empresa'):
            self._add(self.desk, self.p_waves, lot=lot)
