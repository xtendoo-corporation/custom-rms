from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

SERIAL = 'odoo.addons.rms_product_state.models.sale_order_line_serial.SaleOrderLineSerial'


@tagged('post_install', '-at_install')
class TestHoldingHook(TransactionCase):
    """Todas las comprobaciones de «serie ocupada» pasan por ``_rms_holding_domain`` (gancho F1)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente gancho'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo gancho', 'list_price': 100.0, 'is_storable': True, 'tracking': 'serial'})
        cls.location = cls.env['stock.warehouse'].search([], limit=1).lot_stock_id
        state = cls.env.ref('rms_product_state.state_ex_demo')
        cls.lot = cls.env['stock.lot'].create({
            'name': 'HK-1', 'product_id': cls.product.id, 'company_id': cls.env.company.id,
            'product_state_id': state.id, 'custom_price': 100.0})
        cls.env['stock.quant']._update_available_quantity(cls.product, cls.location, 1.0, lot_id=cls.lot)

    def _order_with_serial(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.env.uid})
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 1})
        serial = self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': self.lot.id})
        return order, line, serial

    def test_default_domain_excludes_cancelled(self):
        order, line, serial = self._order_with_serial()
        Serial = self.env['sale.order.line.serial']
        scope = [('lot_id', '=', self.lot.id)]
        self.assertEqual(Serial.search(Serial._rms_holding_domain() + scope), serial)
        order.action_cancel()
        self.assertFalse(Serial.search(Serial._rms_holding_domain() + scope))

    def test_uniqueness_quant_and_selector_use_the_hook(self):
        _order, _line, serial = self._order_with_serial()
        other = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': self.env.uid})
        line2 = self.env['sale.order.line'].create({
            'order_id': other.id, 'product_id': self.product.id, 'product_uom_qty': 1})
        with self.assertRaises(ValidationError):
            self.env['sale.order.line.serial'].create({'sale_order_line_id': line2.id, 'lot_id': self.lot.id})
        quant = self.env['stock.quant'].search([('lot_id', '=', self.lot.id)])
        self.assertTrue(quant.rms_reserved_order_id)
        # Con un gancho que dice «nada está ocupado» las tres comprobaciones lo respetan.
        with patch(f'{SERIAL}._rms_holding_domain', return_value=[('id', '=', 0)]):
            quant.invalidate_recordset()
            self.assertFalse(quant.rms_reserved_order_id)
            self.env['sale.order.line.serial'].create({'sale_order_line_id': line2.id, 'lot_id': self.lot.id})
            wiz = self.env['sale.order.line.serial.selector.wizard'].create({
                'sale_order_line_id': line2.id, 'state_code': 'ex_demo'})
            self.assertFalse(wiz.lot_candidates[0]['reserved_by'])
        self.assertTrue(serial.exists())
