from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from .common import ReservationCase, freeze_time


@tagged('post_install', '-at_install')
class TestExtend(ReservationCase):

    def _extend(self, user, order, days):
        wiz = self.env['rms.sale.reservation.extend.wizard'].with_user(user).create({
            'order_id': order.id, 'days': days})
        return wiz.action_extend()

    def test_salesman_extends_up_to_five_working_days(self):
        with freeze_time(self.local(2026, 12, 16, 10)):  # miércoles
            order = self._quote(self.user_a, self.lots[0])
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 17, 10))
            for expected in ((2026, 12, 18), (2026, 12, 21), (2026, 12, 22), (2026, 12, 23)):
                self._extend(self.user_a, order, 1)
                self.assertEqual(order.rms_reservation_deadline, self.local(*expected, 10))
            # miércoles 23 = 5.º día laborable desde el inicio (miércoles 16): el 6.º no se puede.
            with self.assertRaises(UserError):
                self._extend(self.user_a, order, 1)
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 23, 10))

    def test_one_shot_six_days_rejected_for_salesman_allowed_for_manager(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
            with self.assertRaises(UserError):
                self._extend(self.user_a, order, 5)  # desde el plazo actual (+1) serían 6 desde el inicio
            self._extend(self.manager, order, 5)     # supervisor: sin tope
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 24, 10))
            self._extend(self.manager, order, 10)
            self.assertEqual(order.rms_reservation_deadline, self.local(2027, 1, 8, 10))

    def test_other_salesman_cannot_extend(self):
        order = self._quote(self.user_a, self.lots[0])
        with self.assertRaises(Exception):
            self._extend(self.user_b, order, 1)

    def test_extend_from_grace_returns_to_active(self):
        with freeze_time(self.local(2026, 12, 16, 10)):
            order = self._quote(self.user_a, self.lots[0])
            order.rms_reservation_state = 'grace'
            self._extend(self.user_a, order, 1)
            self.assertEqual(order.rms_reservation_state, 'active')
            self.assertEqual(order.rms_reservation_deadline, self.local(2026, 12, 18, 10))
        self.assertIn('Reserva ampliada', order.message_ids[0].body)

    def test_form_button(self):
        order = self._quote(self.user_a, self.lots[0])
        action = order.with_user(self.user_a).action_rms_extend_reservation()
        self.assertEqual(action['res_model'], 'rms.sale.reservation.extend.wizard')
