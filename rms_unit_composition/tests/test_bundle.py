from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import CompositionCommon


@tagged('post_install', '-at_install')
class TestBundle(CompositionCommon):

    def setUp(self):
        super().setUp()
        self.lot_a = self._lot(self.p_desk, 'LEO-1', price=100.0)
        self.lot_b = self._lot(self.p_desk, 'LEO-2', price=300.0)
        self.bundle = self.env['rms.unit.bundle'].with_user(self.salesman).create({
            'name': 'Paquete LEOPARD',
            'price_total': 1040.0,
            'line_ids': [
                (0, 0, {'lot_id': self.lot_a.id}),
                (0, 0, {'lot_id': self.lot_b.id}),
                (0, 0, {'product_id': self.p_cable.id, 'quantity': 4, 'internal_price': 10.0}),
            ],
        })

    def _approved(self):
        self.bundle.action_distribute()
        self.bundle.with_user(self.manager).action_approve()
        return self.bundle

    def _add_to_order(self, bundle=None, order=None, user=None, partner=None):
        wiz = self.env['rms.unit.bundle.add.order.wizard'].with_user(user or self.salesman).create({
            'bundle_id': (bundle or self.bundle).id,
            'order_id': order.id if order else False,
            'partner_id': (partner or self.partner).id,
        })
        return wiz.action_confirm()

    def test_01_distribute_proportional(self):
        self.bundle.action_distribute()
        lines = self.bundle.line_ids
        self.assertEqual(lines[0].internal_price, 250.0)
        self.assertEqual(lines[1].internal_price, 750.0)
        self.assertEqual(lines[2].internal_price, 10.0)  # sin serie: se queda como está
        self.assertEqual(self.bundle.allocated_total, 1040.0)
        self.assertFalse(self.bundle.allocation_mismatch)

    def test_02_distribute_equal_without_custom_price(self):
        self.lot_a.custom_price = 0.0
        self.lot_b.custom_price = 0.0
        self.bundle.action_distribute()
        self.assertEqual(self.bundle.line_ids[0].internal_price, 500.0)
        self.assertEqual(self.bundle.line_ids[1].internal_price, 500.0)

    def test_03_approve_only_manager(self):
        self.bundle.action_distribute()
        with self.assertRaisesRegex(UserError, 'Solo Dirección'):
            self.bundle.with_user(self.salesman).action_approve()
        self.bundle.with_user(self.manager).action_approve()
        self.assertEqual(self.bundle.state, 'approved')
        self.assertEqual(self.bundle.approved_by_id, self.manager)
        # Sin precio no se aprueba.
        other = self.env['rms.unit.bundle'].create({
            'name': 'Sin precio', 'line_ids': [(0, 0, {'product_id': self.p_cable.id})]})
        with self.assertRaisesRegex(UserError, 'precio total'):
            other.with_user(self.manager).action_approve()

    def test_04_add_to_order_creates_section_and_lines(self):
        bundle = self._approved()
        action = self._add_to_order()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(bundle.state, 'reserved')
        self.assertEqual(bundle.sale_order_id, order)
        lines = order.order_line
        section = lines.filtered(lambda l: l.display_type == 'line_section')
        self.assertEqual(len(section), 1)
        self.assertEqual(section.name, 'Paquete LEOPARD')
        self.assertFalse(section.collapse_prices)
        products = lines - section
        self.assertEqual(len(products), 3)
        serial_lots = products.serial_ids.lot_id
        self.assertEqual(serial_lots, self.lot_a | self.lot_b)
        self.assertEqual(order.amount_untaxed, 1040.0)
        self.assertTrue(all(l.rms_bundle_id == bundle for l in lines))

    def test_05_hide_piece_prices_collapses_section(self):
        self.bundle.show_piece_prices = False
        self._approved()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        section = order.order_line.filtered(lambda l: l.display_type == 'line_section')
        self.assertTrue(section.collapse_prices)
        self.bundle.show_piece_prices = True
        self.assertFalse(section.collapse_prices)

    def test_06_second_order_blocked(self):
        bundle = self._approved()
        self._add_to_order()
        with self.assertRaisesRegex(UserError, 'ya está en el presupuesto'):
            self._add_to_order(user=self.manager)
        self.assertEqual(bundle.state, 'reserved')

    def test_07_cancel_order_releases_bundle(self):
        bundle = self._approved()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        order.action_cancel()
        self.assertEqual(bundle.state, 'approved')
        self.assertFalse(bundle.sale_order_id)
        # Otro presupuesto ya puede cogerlo.
        order2 = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        self.assertEqual(bundle.sale_order_id, order2)

    def test_08_delete_lines_releases_bundle(self):
        bundle = self._approved()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        order.order_line.filtered(lambda l: l.product_id == self.p_cable).unlink()
        self.assertEqual(bundle.state, 'approved')
        self.assertFalse(bundle.sale_order_id)

    def test_09_confirm_order_marks_sold(self):
        bundle = self._approved()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        order.action_confirm()
        self.assertEqual(bundle.state, 'sold')

    def test_10_demo_and_new_lots_rejected(self):
        demo = self._lot(self.p_desk, 'DEMO-1', state=self.state_demo)
        new = self._lot(self.p_desk, 'NEW-1', state=self.state_new)
        for lot, text in ((demo, 'Demo'), (new, 'Nuevo')):
            with self.assertRaisesRegex(ValidationError, text):
                self.env['rms.unit.bundle'].create({
                    'name': 'X', 'line_ids': [(0, 0, {'lot_id': lot.id})]})

    def test_11_lot_in_two_bundles_allowed_but_not_twice_in_one(self):
        other = self.env['rms.unit.bundle'].create({
            'name': 'Solo LEO-1', 'line_ids': [(0, 0, {'lot_id': self.lot_a.id})]})
        self.assertEqual(self.lot_a.active_bundle_ids, self.bundle | other)
        with self.assertRaisesRegex(ValidationError, 'repetido'):
            self.env['rms.unit.bundle'].create({
                'name': 'Doble', 'line_ids': [(0, 0, {'lot_id': self.lot_b.id}), (0, 0, {'lot_id': self.lot_b.id})]})

    def test_12_bundle_locks_composition_changes(self):
        desk = self.lot_a
        with self.assertRaisesRegex(UserError, 'en el paquete Paquete LEOPARD'):
            self._add(desk, self.p_waves, user=self.salesman)
        self.assertTrue(self._add(desk, self.p_waves, user=self.manager))

    def test_13_propose_change_creates_activity(self):
        self.env['rms.unit.bundle.propose.wizard'].with_user(self.salesman).create({
            'bundle_id': self.bundle.id, 'text': 'Quitar un cable', 'proposed_price': 990.0,
        }).action_confirm()
        activity = self.env['mail.activity'].search([
            ('res_model', '=', 'rms.unit.bundle'), ('res_id', '=', self.bundle.id),
            ('user_id', '=', self.manager.id)])
        self.assertTrue(activity)
        self.assertEqual(self.bundle.price_total, 1040.0)  # no cambia nada

    def test_14_lines_locked_after_approval(self):
        self._approved()
        with self.assertRaisesRegex(UserError, 'Propuesto'):
            self.bundle.line_ids[0].with_user(self.salesman).internal_price = 1.0
        with self.assertRaisesRegex(UserError, 'precio total'):
            self.bundle.with_user(self.salesman).price_total = 5.0

    def test_15_pack_with_second_hand_only_in_pack_and_boxes_without_price(self):
        """Con «2ª Mano solo en paquete» activo y las cajas a 0 €, el paquete se presupuesta: el precio lo
        pone el reparto del paquete. Una caja suelta sigue bloqueada."""
        self.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', True)
        self.lot_a.custom_price = 0.0
        self.lot_b.custom_price = 0.0
        bundle = self._approved()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        self.assertEqual(bundle.state, 'reserved')
        self.assertEqual(order.order_line.serial_ids.lot_id, self.lot_a | self.lot_b)
        self.assertEqual(order.amount_untaxed, 1040.0)
        loose = self._lot(self.p_desk, 'LEO-3', price=200.0)
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.p_desk.id, 'product_uom_qty': 1})
        with self.assertRaisesRegex(ValidationError, 'no se presupuestan sueltas'), self.cr.savepoint():
            self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': loose.id})

    # ------------------------------------------------------------------
    # La unidad manda: paquetes que comparten cajas
    # ------------------------------------------------------------------
    def _single(self, lot=None, price=400.0):
        """Paquete aprobado con una sola caja (por defecto LEO-1, que también está en el LEOPARD)."""
        single = self.env['rms.unit.bundle'].with_user(self.salesman).create({
            'name': 'Solo %s' % (lot or self.lot_a).name, 'price_total': price,
            'line_ids': [(0, 0, {'lot_id': (lot or self.lot_a).id})]})
        single.action_distribute()
        single.with_user(self.manager).action_approve()
        return single

    def test_16_reserving_a_pack_blocks_packs_sharing_a_box(self):
        big = self._approved()
        single = self._single()
        self.assertEqual(single.availability, 'available')
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        single.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(single.availability, 'blocked')
        self.assertIn('LEO-1', single.blocked_reason)
        self.assertIn(order.name, single.blocked_reason)
        self.assertIn(big.name, single.blocked_reason)
        self.assertNotIn(self.partner.name, single.blocked_reason)  # sin cliente
        self.assertEqual(big.availability, 'available')  # el reservado no se bloquea a sí mismo
        self.assertIn(single, self.env['rms.unit.bundle'].search([('availability', '=', 'blocked')]))
        with self.assertRaisesRegex(UserError, 'no está disponible'):
            self._add_to_order(bundle=single, user=self.manager)
        self.assertEqual(single.state, 'approved')
        # Al cancelar el presupuesto vuelve a estar disponible y se puede presupuestar.
        order.action_cancel()
        single.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(single.availability, 'available')
        self._add_to_order(bundle=single)
        self.assertEqual(single.state, 'reserved')
        big.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(big.availability, 'blocked')

    def test_17_expired_reservation_frees_the_other_packs(self):
        self._approved()
        single = self._single()
        order = self.env['sale.order'].browse(self._add_to_order()['res_id'])
        self.assertEqual(order.rms_reservation_state, 'active')
        order._rms_release_reservation('expired')
        single.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(single.availability, 'available')
        self._add_to_order(bundle=single)
        self.assertEqual(single.state, 'reserved')

    def test_18_selling_a_pack_blocks_the_others_for_good(self):
        big = self._approved()
        single = self._single()
        order = self.env['sale.order'].browse(self._add_to_order(bundle=single)['res_id'])
        order.action_confirm()
        self.assertEqual(single.state, 'sold')
        big.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(big.availability, 'blocked')
        self.assertIn('vendida', big.blocked_reason)
        self.assertIn('ya no está disponible', big.message_ids[0].body)
        with self.assertRaisesRegex(UserError, 'no está disponible'):
            self._add_to_order(bundle=big)

    def test_19_pack_without_shared_boxes_is_not_affected(self):
        self._approved()
        other_lot = self._lot(self.p_desk, 'LEO-9', price=100.0)
        alone = self._single(lot=other_lot)
        self._add_to_order()
        alone.invalidate_recordset(['availability', 'blocked_reason'])
        self.assertEqual(alone.availability, 'available')
        self.assertFalse(alone.blocked_reason)

