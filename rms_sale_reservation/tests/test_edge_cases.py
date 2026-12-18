from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, tagged

from .common import ReservationCase


@tagged('post_install', '-at_install')
class TestEdgeCases(ReservationCase):

    def _deliver(self, order):
        order.action_confirm()
        picking = order.picking_ids
        picking.action_assign()
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        return picking

    def test_return_with_refund_leaves_the_unit_free(self):
        order = self._quote(self.user_a, self.lots[0])
        picking = self._deliver(order)
        self.assertFalse(self.lots[0].rms_held)
        wiz = self.env['stock.return.picking'].with_context(
            active_id=picking.id, active_model='stock.picking').create({})
        wiz.product_return_moves.write({'quantity': 1, 'to_refund': True})
        ret = self.env['stock.picking'].browse(wiz.action_create_returns()['res_id'])
        ret.action_assign()
        ret.move_ids.picked = True
        ret.button_validate()
        self.assertEqual(ret.state, 'done')
        self.assertEqual(order.order_line.qty_delivered, 0)   # la devolución bajó lo entregado...
        self.lots[0].invalidate_recordset()
        self.assertFalse(self.lots[0].rms_held)               # ...pero la serie no queda apartada
        self.assertEqual(self._quote(self.user_b, self.lots[0]).rms_reservation_state, 'active')

    def test_supervisor_releases_confirmed_unit_salesman_cannot(self):
        order = self._quote(self.user_a, self.lots[1])
        order.action_confirm()
        serial = order.order_line.serial_ids
        with self.assertRaises(AccessError):
            serial.with_user(self.user_a).action_rms_release()
        serial.with_user(self.manager).action_rms_release()
        self.lots[1].invalidate_recordset()
        self.assertFalse(self.lots[1].rms_held)

    def test_supervisor_releases_quote_reservation(self):
        order = self._quote(self.user_a, self.lots[1])
        order.order_line.serial_ids.with_user(self.manager).action_rms_release()
        self.assertEqual(order.rms_reservation_state, 'expired')

    def test_state_change_of_held_unit_is_blocked_for_salesmen(self):
        """Cambiar el estado de una serie lo restringe ya rms_product_state a Inventario (administrador):
        un comercial no puede tocar una serie reservada."""
        self._quote(self.user_a, self.lots[0])
        demo = self.env.ref('rms_product_state.state_demo')
        with self.assertRaises(AccessError):
            self.lots[0].with_user(self.user_b).write({'product_state_id': demo.id})
        with self.assertRaises(AccessError):
            self.lots[0].with_user(self.user_a).write({'product_state_id': demo.id})

    def test_duplicate_quote_does_not_reserve(self):
        order = self._quote(self.user_a, self.lots[0])
        copy = order.copy()
        self.assertEqual(copy.rms_reservation_state, 'none')
        self.assertFalse(copy.order_line.serial_ids)

    def test_multicompany_uses_the_calendar_of_the_order_company(self):
        company2 = self.env['res.company'].create({'name': 'Compañía 2 reservas'})
        company2.resource_calendar_id.tz = 'America/Mexico_City'
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'company_id': company2.id})
        self.assertEqual(order._rms_calendar(), company2.resource_calendar_id)
        self.assertEqual(order._rms_calendar().tz, 'America/Mexico_City')
        self.assertNotEqual(order._rms_calendar(), self.calendar)

    def test_cron_processes_all_companies(self):
        company2 = self.env['res.company'].create({'name': 'Compañía 3 reservas'})
        order = self._quote(self.user_a, self.lots[0])
        order.sudo().write({'company_id': company2.id})
        order.sudo().rms_reservation_deadline = '2020-01-01 10:00:00'
        self.env['sale.order'].with_company(self.company)._cron_rms_reservation_expire()
        self.assertEqual(order.sudo().rms_reservation_state, 'grace')

    def test_adding_serial_to_confirmed_order_does_not_restart_timer(self):
        order = self._quote(self.user_a, self.lots[0])
        order.action_confirm()
        self.assertEqual(order.rms_reservation_state, 'done')
        # el temporizador solo arranca en presupuestos (borrador/enviado); un pedido confirmado no
        self.assertFalse(order._rms_start_reservation())
        self.assertEqual(order.rms_reservation_state, 'done')
