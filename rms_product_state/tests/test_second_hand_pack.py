from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

MESSAGE = 'Las unidades de 2ª Mano no se presupuestan sueltas: selecciona un paquete de 2ª Mano.'


@tagged('post_install', '-at_install')
class TestSecondHandOnlyInPack(TransactionCase):
    """2ª Mano no se presupuesta suelta; Ex-Demo sí; los paquetes saltan el bloqueo con contexto/método."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].set_param('rms_product_state.limit_discontinued_stock', False)
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', True)
        cls.second_hand = cls.env.ref('rms_product_state.state_second_hand')
        cls.ex_demo = cls.env.ref('rms_product_state.state_ex_demo')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente 2M paquete'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo 2M paquete', 'list_price': 100.0, 'is_storable': True, 'tracking': 'serial'})

    def _lot(self, name, state, price=50.0):
        return self.env['stock.lot'].create({
            'name': name, 'product_id': self.product.id, 'company_id': self.env.company.id,
            'product_state_id': state.id, 'custom_price': price})

    def _line(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        return self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 1})

    def test_loose_second_hand_is_blocked_everywhere(self):
        lot = self._lot('SH-1', self.second_hand)
        line = self._line()
        Serial = self.env['sale.order.line.serial']
        with self.assertRaisesRegex(ValidationError, MESSAGE), self.cr.savepoint():
            Serial.create({'sale_order_line_id': line.id, 'lot_id': lot.id})
        wizard = self.env['sale.order.line.serial.selector.wizard'].create({
            'sale_order_line_id': line.id, 'state_code': 'second_hand', 'lot_ids': [(6, 0, lot.ids)]})
        self.assertEqual(wizard.pack_notice, MESSAGE)
        self.assertFalse(wizard.lot_candidates)      # el selector no ofrece 2ª Mano suelta
        with self.assertRaisesRegex(ValidationError, MESSAGE), self.cr.savepoint():
            wizard.action_confirm()
        # write: cambiar una serie Ex-Demo por una 2ª Mano
        serial = Serial.create({'sale_order_line_id': line.id, 'lot_id': self._lot('ED-1', self.ex_demo).id})
        with self.assertRaisesRegex(ValidationError, MESSAGE), self.cr.savepoint():
            serial.write({'lot_id': lot.id})
        # por la línea (create con serial_ids)
        with self.assertRaisesRegex(ValidationError, MESSAGE), self.cr.savepoint():
            self.env['sale.order.line'].create({
                'order_id': line.order_id.id, 'product_id': self.product.id, 'product_uom_qty': 1,
                'serial_ids': [(0, 0, {'lot_id': lot.id})]})

    def test_ex_demo_still_loose(self):
        line = self._line()
        lot = self._lot('ED-2', self.ex_demo)
        self.env['sale.order.line.serial.selector.wizard'].create({
            'sale_order_line_id': line.id, 'state_code': 'ex_demo', 'lot_ids': [(6, 0, lot.ids)]}).action_confirm()
        self.assertEqual(line.serial_ids.lot_id, lot)

    def test_pack_can_skip_the_block(self):
        lots = self._lot('SH-2', self.second_hand) | self._lot('SH-3', self.second_hand)
        line = self._line()
        line._rms_add_pack_serials(lots)
        self.assertEqual(line.serial_ids.lot_id, lots)
        self.assertEqual(line.product_uom_qty, 2)
        self.assertEqual(line.price_unit, 50.0)
        other = self._line()
        lot = self._lot('SH-4', self.second_hand)
        self.env['sale.order.line.serial'].with_context(rms_second_hand_from_pack=True).create(
            {'sale_order_line_id': other.id, 'lot_id': lot.id})
        self.assertEqual(other.serial_ids.lot_id, lot)

    def test_switch_off_allows_loose_second_hand(self):
        self.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        line = self._line()
        lot = self._lot('SH-5', self.second_hand)
        self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': lot.id})
        self.assertEqual(line.serial_ids.lot_id, lot)

    def test_pack_does_not_require_box_price(self):
        """Dentro de un paquete la caja no necesita precio propio; suelta (Ex-Demo) sí."""
        lot = self._lot('SH-PACK-0', self.second_hand, price=0.0)
        line = self._line()
        line._rms_add_pack_serials(lot)
        self.assertEqual(line.serial_ids.lot_id, lot)
        ex = self._lot('EX-0', self.ex_demo, price=0.0)
        with self.assertRaisesRegex(ValidationError, 'no tiene precio'), self.cr.savepoint():
            self.env['sale.order.line.serial'].create({'sale_order_line_id': self._line().id, 'lot_id': ex.id})
