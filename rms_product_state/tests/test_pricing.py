from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestSerialPricing(TransactionCase):
    """Precio NETO por nº de serie (+ descuento de la tarifa del cliente) y precio editable en línea."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # estos tests presupuestan 2ª Mano suelta: el bloqueo tiene su propio test (test_second_hand_pack)
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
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

    def test_state_has_no_discount_field(self):
        """El descuento por estado se eliminó: el precio de la serie es el neto final."""
        self.assertNotIn('default_discount', self.env['product.state']._fields)

    def test_lot_without_price_cannot_be_quoted(self):
        """2ª Mano / Ex-Demo: sin precio de lote no se presupuesta (ya no hay tarifa de reserva)."""
        for state, name in ((self.second_hand, 'PR-1'), (self.ex_demo, 'PR-1B')):
            lot = self._lot(name, state)
            self.assertFalse(lot.custom_price)
            msg = 'La caja %s \\(%s\\) no tiene precio: ponle precio en su ficha antes de presupuestarla' % (
                name, state.name)
            # create
            line = self.env['sale.order.line'].create({
                'order_id': self.order.id, 'product_id': self.product.id, 'product_uom_qty': 1})
            with self.assertRaisesRegex(ValidationError, msg), self.env.cr.savepoint():
                self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': lot.id})
            # selector (wizard)
            wizard = self.env['sale.order.line.serial.selector.wizard'].create({
                'sale_order_line_id': line.id, 'state_code': state.code, 'lot_ids': [(6, 0, lot.ids)]})
            with self.assertRaisesRegex(ValidationError, msg), self.env.cr.savepoint():
                wizard.action_confirm()
            self.assertFalse(line.serial_ids)
            # write: cambiar una serie con precio por otra sin precio
            ok = self._lot(name + '-OK', state, 50.0)
            serial = self.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': ok.id})
            with self.assertRaisesRegex(ValidationError, msg), self.env.cr.savepoint():
                serial.write({'lot_id': lot.id})

    def test_lot_state_change_without_price_is_allowed(self):
        """Cambiar el estado en la ficha no exige precio; la obligación es al presupuestar."""
        lot = self._lot('PR-1C', self.env.ref('rms_product_state.state_new'))
        lot.product_state_id = self.second_hand
        lot.product_state_id = self.ex_demo
        self.assertEqual(lot.product_state_code, 'ex_demo')

    def test_new_state_uses_tariff_without_discount(self):
        lot = self._lot('PR-1D', self.env.ref('rms_product_state.state_new'))
        line = self.env['sale.order.line'].create({
            'order_id': self.order.id, 'product_id': self.product.id, 'product_uom_qty': 1})
        self.assertEqual(line.price_unit, 100.0)
        self.assertEqual(line.discount, 0.0)
        self.assertFalse(lot.custom_price)

    def test_lot_price_wins_over_tariff(self):
        line = self._line(self._lot('PR-2', self.ex_demo, 80.0))
        self.assertEqual(line.price_unit, 80.0)
        self.assertAlmostEqual(line.discount, 0.0)

    def test_lot_price_is_net_final(self):
        """Lote 1000 € => línea 1000 € sin descuento => subtotal 1000 €."""
        for state, name in ((self.second_hand, 'PR-A'), (self.ex_demo, 'PR-B')):
            line = self._line(self._lot(name, state, 1000.0))
            self.assertEqual(line.price_unit, 1000.0)
            self.assertEqual((line.discount1, line.discount2, line.discount3), (0.0, 0.0, 0.0))
            self.assertAlmostEqual(line.price_subtotal, 1000.0)

    def _pricelist_order(self, discount):
        pricelist = self.env['product.pricelist'].create({
            'name': 'Tarifa dto %s' % discount,
            'item_ids': [(0, 0, {
                'applied_on': '3_global', 'compute_price': 'percentage',
                'percent_price': discount, 'discount1': discount})],
        })
        return self.env['sale.order'].create({
            'partner_id': self.partner.id, 'pricelist_id': pricelist.id})

    def test_customer_pricelist_discount_applies_over_net_price(self):
        """Cliente con tarifa del 10 %: neto × 0,9. El precio de la línea sigue siendo el neto."""
        for state, name in ((self.second_hand, 'PR-T1'), (self.ex_demo, 'PR-T2')):
            line = self._line(self._lot(name, state, 1000.0), order=self._pricelist_order(10.0))
            self.assertEqual(line.price_unit, 1000.0)
            self.assertAlmostEqual(line.discount1, 10.0)
            self.assertAlmostEqual(line.price_subtotal, 900.0)

    def test_customer_without_discount_pays_net_price(self):
        """Cliente sin descuento en su tarifa: el neto de la serie, tal cual."""
        line = self._line(self._lot('PR-T3', self.second_hand, 1000.0), order=self._pricelist_order(0.0))
        self.assertEqual(line.price_unit, 1000.0)
        self.assertEqual((line.discount1, line.discount2, line.discount3), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(line.price_subtotal, 1000.0)

    def test_triple_discount_pricelist_over_net_price(self):
        pricelist = self.env['product.pricelist'].create({
            'name': 'Tarifa 10+5',
            'item_ids': [(0, 0, {
                'applied_on': '3_global', 'compute_price': 'percentage', 'percent_price': 14.5,
                'discount1': 10.0, 'discount2': 5.0})],
        })
        order = self.env['sale.order'].create({'partner_id': self.partner.id, 'pricelist_id': pricelist.id})
        line = self._line(self._lot('PR-T4', self.second_hand, 1000.0), order=order)
        self.assertEqual((line.discount1, line.discount2), (10.0, 5.0))
        self.assertAlmostEqual(line.price_subtotal, 855.0)

    def test_mixed_boxes_average(self):
        line = self._line(self._lot('PR-3', self.second_hand, 60.0),
                          self._lot('PR-4', self.second_hand, 100.0))
        self.assertEqual(line.price_unit, 80.0)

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
        self.assertAlmostEqual(line.discount, 0.0)
