from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestNewSerialInQuote(TransactionCase):
    """Series Nuevo seleccionables en el presupuesto: precio de tarifa, con stock y en un solo presupuesto."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].set_param('rms_product_state.limit_discontinued_stock', False)
        cls.state_new = cls.env.ref('rms_product_state.state_new')
        cls.demo = cls.env.ref('rms_product_state.state_demo')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente nuevo serie'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo nuevo serie', 'list_price': 500.0, 'is_storable': True, 'tracking': 'serial'})
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)

    def _lot(self, name, state=None, stock=True):
        lot = self.env['stock.lot'].create({
            'name': name, 'product_id': self.product.id, 'company_id': self.env.company.id,
            'product_state_id': (state or self.state_new).id})
        if stock:
            self.env['stock.quant']._update_available_quantity(
                self.product, self.warehouse.lot_stock_id, 1.0, lot_id=lot)
        return lot

    def _line(self, order=None):
        order = order or self.env['sale.order'].create({'partner_id': self.partner.id})
        return self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 1})

    def _wizard(self, line, state_code, lots):
        return self.env['sale.order.line.serial.selector.wizard'].create({
            'sale_order_line_id': line.id, 'state_code': state_code, 'lot_ids': [(6, 0, lots.ids)]})

    def test_wizard_offers_only_new_with_stock(self):
        in_stock = self._lot('NS-1')
        no_stock = self._lot('NS-2', stock=False)
        wiz = self._wizard(self._line(), 'new', in_stock)
        ids = [c['id'] for c in wiz.lot_candidates]
        self.assertIn(in_stock.id, ids)
        self.assertNotIn(no_stock.id, ids)

    def test_new_serial_uses_tariff_without_price_requirement(self):
        lot = self._lot('NS-3')
        self.assertFalse(lot.custom_price)
        line = self._line()
        self._wizard(line, 'new', lot).action_confirm()
        self.assertEqual(line.serial_ids.lot_id, lot)
        self.assertEqual(line.price_unit, 500.0)
        self.assertEqual(line.discount, 0.0)
        self.assertEqual(line.serial_ids.price_unit, 0.0)

    def test_new_serial_ignores_stray_custom_price(self):
        lot = self._lot('NS-3B')
        lot.custom_price = 99.0
        line = self._line()
        self._wizard(line, 'new', lot).action_confirm()
        self.assertEqual(line.price_unit, 500.0)

    def test_new_serial_cannot_be_in_two_quotes(self):
        lot = self._lot('NS-4')
        self._wizard(self._line(), 'new', lot).action_confirm()
        other = self._line()
        with self.assertRaisesRegex(ValidationError, 'asignado en otro presupuesto|reservado por'), self.cr.savepoint():
            self._wizard(other, 'new', lot).action_confirm()
        # y el selector la enseña reservada por el otro comercial
        wiz = self._wizard(other, 'new', self.env['stock.lot'])
        self.assertTrue(next(c for c in wiz.lot_candidates if c['id'] == lot.id)['reserved_by'])

    def test_new_serial_without_stock_is_rejected(self):
        lot = self._lot('NS-5', stock=False)
        with self.assertRaisesRegex(ValidationError, 'no está en el inventario'), self.cr.savepoint():
            self.env['sale.order.line.serial'].create({
                'sale_order_line_id': self._line().id, 'lot_id': lot.id})

    def test_demo_serial_still_rejected(self):
        demo = self._lot('NS-6', state=self.demo)
        with self.assertRaisesRegex(ValidationError, 'Nuevo, 2ª Mano o Ex-Demo'), self.cr.savepoint():
            self.env['sale.order.line.serial'].create({
                'sale_order_line_id': self._line().id, 'lot_id': demo.id})

    def test_confirm_reserves_chosen_new_serial(self):
        lots = [self._lot('NS-9'), self._lot('NS-10')]
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        line = self._line(order)
        self._wizard(line, 'new', lots[1]).action_confirm()
        order.action_confirm()
        picking = order.picking_ids
        picking.action_assign()
        self.assertEqual(picking.move_line_ids.lot_id, lots[1])
