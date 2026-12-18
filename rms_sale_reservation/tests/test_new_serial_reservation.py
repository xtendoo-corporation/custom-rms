from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import ReservationCase


@tagged('post_install', '-at_install')
class TestNewSerialReservation(ReservationCase):
    """D4: «Nuevo condicionado a stock» reserva SOLO las series concretas elegidas (mismo mecanismo, sin
    reserva por cantidad)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.new_state = cls.env.ref('rms_product_state.state_new')
        cls.new_lots = cls.env['stock.lot']
        for i in range(3):
            lot = cls.env['stock.lot'].create({
                'name': 'RN-%d' % i, 'product_id': cls.product.id, 'company_id': cls.company.id,
                'product_state_id': cls.new_state.id})
            cls.env['stock.quant']._update_available_quantity(cls.product, cls.location, 1.0, lot_id=lot)
            cls.new_lots |= lot

    def test_chosen_new_serials_are_reserved_with_deadline(self):
        order = self._quote(self.user_a, self.new_lots[0] | self.new_lots[1])
        self.assertEqual(order.rms_reservation_state, 'active')
        self.assertTrue(order.rms_reservation_deadline)
        held = self.new_lots._rms_is_held()
        self.assertEqual([k for k, v in held.items() if v], [self.new_lots[0].id, self.new_lots[1].id])
        with self.assertRaises(ValidationError):
            self._quote(self.user_b, self.new_lots[1])
        # la que nadie eligió sigue libre para otro comercial
        self.assertEqual(self._quote(self.user_b, self.new_lots[2]).rms_reservation_state, 'active')

    def test_new_serial_is_released_on_expiry_and_cancel(self):
        order = self._quote(self.user_a, self.new_lots[0])
        order._rms_release_reservation('expired')
        self.assertFalse(self.new_lots[0].rms_held)
        order.action_rms_reserve_again()
        order.action_cancel()
        self.assertFalse(self.new_lots[0].rms_held)

    def test_line_without_series_does_not_reserve_by_quantity(self):
        """Sin series elegidas no hay reserva ni temporizador: nada se aparta por cantidad."""
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.user_a.id})
        self.env['sale.order.line'].create({'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 3})
        self.assertEqual(order.rms_reservation_state, 'none')
        self.assertFalse(self.new_lots.filtered('rms_held'))
