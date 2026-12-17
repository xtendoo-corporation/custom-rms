from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestSerialPricing(TransactionCase):
    """Precio por nº de serie, descuento del estado y precio editable en línea."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # independiente del ajuste de la BD (el límite de Descontinuado tiene sus propios tests)
        cls.env['ir.config_parameter'].set_param('rms_product_state.limit_discontinued_stock', False)
        cls.second_hand = cls.env.ref('rms_product_state.state_second_hand')
        cls.ex_demo = cls.env.ref('rms_product_state.state_ex_demo')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente precios'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo precios', 'list_price': 100.0,
            'is_storable': True, 'tracking': 'serial',
        })
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id})

    def _lot(self, name, state, price=0.0):
        return self.env['stock.lot'].create({
            'name': name, 'product_id': self.product.id,
            'company_id': self.env.company.id,
            'product_state_id': state.id, 'custom_price': price,
        })

    def _line(self, *lots, order=None):
        line = self.env['sale.order.line'].create({
            'order_id': (order or self.order).id, 'product_id': self.product.id,
            'product_uom_qty': len(lots) or 1,
        })
        for lot in lots:
            self.env['sale.order.line.serial'].create({
                'sale_order_line_id': line.id, 'lot_id': lot.id})
        return line

    def test_default_discount_is_in_state(self):
        self.assertEqual(self.second_hand.default_discount, 10.0)
        self.assertEqual(self.ex_demo.default_discount, 10.0)
        with self.assertRaises(ValidationError):
            self.second_hand.default_discount = 120

    def test_lot_without_price_uses_tariff(self):
        line = self._line(self._lot('PR-1', self.second_hand))
        self.assertEqual(line.price_unit, 100.0)
        self.assertAlmostEqual(line.discount, 10.0)
        self.assertAlmostEqual(line.price_subtotal, 90.0)

    def test_lot_price_wins_over_tariff(self):
        line = self._line(self._lot('PR-2', self.ex_demo, 80.0))
        self.assertEqual(line.price_unit, 80.0)
        self.assertAlmostEqual(line.discount, 10.0)

    def test_lot_price_is_prior_to_state_discount(self):
        """Lote 1000 € => línea 1000 € con el dto del estado => 900 €."""
        for state, name in ((self.second_hand, 'PR-A'), (self.ex_demo, 'PR-B')):
            line = self._line(self._lot(name, state, 1000.0))
            self.assertEqual(line.price_unit, 1000.0)
            self.assertAlmostEqual(line.discount, state.default_discount)
            self.assertAlmostEqual(line.price_subtotal, 900.0)
        self.ex_demo.default_discount = 20.0
        line = self._line(self._lot('PR-C', self.ex_demo, 1000.0))
        self.assertEqual(line.price_unit, 1000.0)
        self.assertAlmostEqual(line.price_subtotal, 800.0)

    def test_changing_state_discount_keeps_existing_lines(self):
        line = self._line(self._lot('PR-D1', self.second_hand, 100.0))
        self.assertAlmostEqual(line.discount, 10.0)
        self.second_hand.default_discount = 15.0
        line.invalidate_recordset()
        self.assertAlmostEqual(line.discount1, 10.0)
        self.assertAlmostEqual(line.price_subtotal, 90.0)
        new = self._line(self._lot('PR-D2', self.second_hand, 100.0))
        self.assertAlmostEqual(new.discount1, 15.0)

    def test_mixed_boxes_average(self):
        line = self._line(self._lot('PR-3', self.second_hand, 60.0),
                          self._lot('PR-4', self.second_hand, 0.0))
        self.assertEqual(line.price_unit, 80.0)

    def test_discount_is_configurable_in_one_place(self):
        self.ex_demo.default_discount = 25.0
        line = self._line(self._lot('PR-5', self.ex_demo, 80.0))
        self.assertAlmostEqual(line.discount, 25.0)

    def test_state_discount_replaces_pricelist_discount(self):
        line = self._line(self._lot('PR-6', self.second_hand))
        self.assertEqual((line.discount1, line.discount2, line.discount3), (10.0, 0.0, 0.0))

    def test_manual_price_is_not_overwritten(self):
        lot = self._lot('PR-7', self.second_hand, 60.0)
        line = self._line(lot)
        line.price_unit = 55.0
        self.assertNotEqual(line.price_unit, line.technical_price_unit)
        # Cambia el precio de la caja: el precio editado en la línea se respeta.
        line.serial_ids.price_unit = 70.0
        self.assertEqual(line.price_unit, 55.0)
        # Y un recálculo completo desde la tarifa sí lo restablece.
        line.with_context(force_price_recomputation=True)._compute_price_unit()
        self.assertEqual(line.price_unit, 70.0)

    def test_removing_serials_returns_to_tariff(self):
        line = self._line(self._lot('PR-9', self.second_hand, 60.0))
        self.assertEqual(line.price_unit, 60.0)
        line.serial_ids.unlink()
        self.assertEqual(line.price_unit, 100.0)
        self.assertAlmostEqual(line.discount, 0.0)

    def test_discontinued_product_keeps_its_price(self):
        self.product.product_tmpl_id.product_state_id = self.env.ref('rms_product_state.state_discontinued')
        line = self.env['sale.order.line'].create({
            'order_id': self.order.id, 'product_id': self.product.id})
        self.assertEqual(line.price_unit, 100.0)

    def test_commercial_cannot_edit_price(self):
        if not self.env.ref('custom.comerciales', raise_if_not_found=False):
            group = self.env['res.groups'].create({'name': 'Comerciales prueba precio'})
            self.env['ir.model.data'].create({
                'module': 'custom', 'name': 'comerciales',
                'model': 'res.groups', 'res_id': group.id})
        user = new_test_user(
            self.env, login='precio_comercial',
            groups='base.group_user,sales_team.group_sale_salesman,custom.comerciales')
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'user_id': user.id})
        line = self._line(self._lot('PR-10', self.second_hand, 60.0), order=order)
        line.with_user(user).write({'price_unit': 1.0, 'discount': 99.0})
        self.assertEqual(line.price_unit, 60.0)
        self.assertAlmostEqual(line.discount, 10.0)
