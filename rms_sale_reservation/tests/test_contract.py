from odoo.tests import tagged

from .common import ReservationCase


@tagged('post_install', '-at_install')
class TestPackContract(ReservationCase):
    """Contrato con los paquetes (Álvaro): ``rms_held`` cambia al reservar, caducar, cancelar, confirmar
    y entregar; los paquetes solo leen, no guardan estado propio."""

    def _held(self, lot):
        return lot.invalidate_recordset() or lot.rms_held

    def test_held_follows_the_life_of_the_reservation(self):
        lot = self.lots[0]
        self.assertFalse(self._held(lot))
        order = self._quote(self.user_a, lot)
        self.assertTrue(self._held(lot))                      # reservar
        order._rms_release_reservation('expired')
        self.assertFalse(self._held(lot))                     # caducar
        order.action_rms_reserve_again()
        self.assertTrue(self._held(lot))
        order.action_cancel()
        self.assertFalse(self._held(lot))                     # cancelar
        order.action_draft()
        order.action_rms_reserve_again()
        order.action_confirm()
        self.assertTrue(self._held(lot))                      # confirmar
        picking = order.picking_ids
        picking.action_assign()
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertFalse(self._held(lot))                     # entregar

    def test_search_domain_for_packs(self):
        order = self._quote(self.user_a, self.lots[1])
        Lot = self.env['stock.lot']
        free = Lot.search([('id', 'in', self.lots.ids), ('rms_held', '=', False)])
        self.assertNotIn(self.lots[1], free)
        self.assertEqual(len(free), 4)
        held = Lot.search([('id', 'in', self.lots.ids), ('rms_held', '=', True)])
        self.assertEqual(held, self.lots[1])
        self.assertTrue(order)

    def test_batch_api_and_info(self):
        order = self._quote(self.user_a, self.lots[0] | self.lots[1])
        flags = self.lots._rms_is_held()
        self.assertEqual({k: v for k, v in flags.items() if v}, {self.lots[0].id: True, self.lots[1].id: True})
        self.assertFalse(flags[self.lots[2].id])
        info = self.lots._rms_holding_info()
        self.assertEqual(set(info), {self.lots[0].id, self.lots[1].id})
        self.assertEqual(info[self.lots[0].id], {
            'order_name': order.name, 'user_id': self.user_a.id,
            'deadline': order.rms_reservation_deadline, 'state': 'active'})
        self.assertNotIn('partner_id', info[self.lots[0].id])

    def test_events_fire(self):
        calls = []
        cls = type(self.env['sale.order'])
        orig_s, orig_r = cls._rms_on_reservation_started, cls._rms_on_reservation_released
        cls._rms_on_reservation_started = lambda s, lots: calls.append(('start', lots.ids))
        cls._rms_on_reservation_released = lambda s, lots: calls.append(('release', lots.ids))
        try:
            order = self._quote(self.user_a, self.lots[0])
            order.action_cancel()
        finally:
            cls._rms_on_reservation_started, cls._rms_on_reservation_released = orig_s, orig_r
        self.assertEqual(calls, [('start', [self.lots[0].id]), ('release', [self.lots[0].id])])
