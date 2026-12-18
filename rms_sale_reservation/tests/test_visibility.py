from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import ReservationCase, freeze_time


@tagged('post_install', '-at_install')
class TestVisibility(ReservationCase):
    """Un comercial sin Inventario ve las reservas de otros (comercial, presupuesto, hasta) sin AccessError,
    sin ver al cliente y sin poder tocarlas."""

    def setUp(self):
        super().setUp()
        with freeze_time(self.local(2026, 12, 16, 10)):
            self.order_a = self._quote(self.user_a, self.lots[0])
        self.lot = self.lots[0]

    def test_salesman_b_reads_reservation_of_a(self):
        Serial = self.env['sale.order.line.serial'].with_user(self.user_b)
        found = Serial.search([('rms_status', 'in', ['active', 'grace', 'confirmed']), ('lot_id', '=', self.lot.id)])
        self.assertEqual(len(found), 1)
        data = found.read(['lot_id', 'product_id', 'rms_user_id', 'rms_order_name', 'rms_deadline', 'rms_status'])[0]
        self.assertEqual(data['rms_user_id'][0], self.user_a.id)
        self.assertEqual(data['rms_order_name'], self.order_a.name)
        self.assertEqual(data['rms_deadline'], self.local(2026, 12, 17, 10))
        self.assertEqual(data['rms_status'], 'active')
        # el presupuesto ajeno sigue sin ser accesible: solo se ve lo de la serie (D5: sin cliente)
        with self.assertRaises(AccessError):
            self.order_a.with_user(self.user_b).read(['partner_id'])

    def test_salesman_b_cannot_modify_it(self):
        serial = self.env['sale.order.line.serial'].with_user(self.user_b).search([('lot_id', '=', self.lot.id)])
        with self.assertRaises(AccessError):
            serial.write({'price_unit': 1})
        with self.assertRaises(AccessError):
            serial.unlink()

    def test_released_reservation_disappears_for_b(self):
        self.order_a._rms_release_reservation('expired')
        Serial = self.env['sale.order.line.serial'].with_user(self.user_b)
        self.assertFalse(Serial.search([('rms_status', 'in', ['active', 'grace', 'confirmed']),
                                        ('lot_id', '=', self.lot.id)]))

    def test_lot_notice_for_b(self):
        lot = self.lot.with_user(self.user_b)
        self.assertTrue(lot.rms_held)
        self.assertIn(self.user_a.name, lot.rms_hold_text)
        self.assertIn(self.order_a.name, lot.rms_hold_text)
        self.assertNotIn('Cliente secreto', lot.rms_hold_text)
        self.assertFalse(self.lots[1].with_user(self.user_b).rms_hold_text)

    def test_quant_columns_for_b(self):
        quant = self.env['stock.quant'].search([('lot_id', '=', self.lot.id), ('location_id.usage', '=', 'internal')])
        quant_b = quant.with_user(self.user_a)  # los quants los lee quien tenga acceso a Existencias
        self.assertEqual(quant_b.rms_reserved_order_name, self.order_a.name)
        self.assertEqual(quant_b.rms_reserved_deadline, self.local(2026, 12, 17, 10))
        self.assertEqual(quant_b.rms_reserved_user_id, self.user_a)
        free = self.env['stock.quant'].search([('lot_id', '=', self.lots[1].id), ('location_id.usage', '=', 'internal')])
        self.assertFalse(free.rms_reserved_order_name)

    def test_selector_shows_who_until_when(self):
        order_b = self.env['sale.order'].with_user(self.user_b).create({
            'partner_id': self.partner.id, 'user_id': self.user_b.id})
        line = self.env['sale.order.line'].with_user(self.user_b).create({
            'order_id': order_b.id, 'product_id': self.product.id, 'product_uom_qty': 1})
        wiz = self.env['sale.order.line.serial.selector.wizard'].with_user(self.user_b).create({
            'sale_order_line_id': line.id, 'state_code': 'ex_demo'})
        candidates = {c['name']: c for c in wiz.lot_candidates}
        self.assertEqual(candidates['RV-0']['reserved_by'], self.user_a.name)
        self.assertTrue(candidates['RV-0']['reserved_until'])
        self.assertFalse(candidates['RV-1']['reserved_by'])
        self.assertFalse(candidates['RV-1']['reserved_until'])

    def test_list_action_search_for_b(self):
        action = self.env.ref('rms_sale_reservation.action_rms_reserved_serials')
        rows = self.env['sale.order.line.serial'].with_user(self.user_b).search_read(
            [('rms_status', 'in', ['active', 'grace', 'confirmed'])],
            ['lot_id', 'rms_user_id', 'rms_order_name', 'rms_deadline', 'rms_status'])
        self.assertIn(self.lot.id, [r['lot_id'][0] for r in rows])
        self.assertTrue(action)
