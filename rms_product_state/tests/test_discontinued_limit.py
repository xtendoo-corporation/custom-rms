from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestDiscontinuedLimit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # estos tests presupuestan 2ª Mano suelta: el bloqueo tiene su propio test (test_second_hand_pack)
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        cls.env['ir.config_parameter'].sudo().set_param(
            'rms_product_state.limit_discontinued_stock', 'True')
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente desc.'})
        cls.product = cls.env['product.product'].create({
            'name': 'Descontinuado limitado', 'list_price': 50.0, 'is_storable': True,
            'product_state_id': cls.env.ref('rms_product_state.state_discontinued').id,
        })
        cls.normal = cls.env['product.product'].create({
            'name': 'Normal', 'list_price': 50.0, 'is_storable': True})
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id})
        cls.wh = cls.order.warehouse_id
        for prod in (cls.product, cls.normal):
            cls.env['stock.quant']._update_available_quantity(prod, cls.wh.lot_stock_id, 5.0)

    def _order(self):
        return self.env['sale.order'].create({'partner_id': self.partner.id})

    def _line(self, order, qty, product=None):
        return self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': (product or self.product).id,
            'product_uom_qty': qty})

    def test_up_to_stock_ok_and_message(self):
        self._line(self.order, 5)
        with self.assertRaisesRegex(ValidationError, 'quedan 0 disponibles'), self.cr.savepoint():
            self._line(self._order(), 1)

    def test_other_orders_count_and_own_line_excluded(self):
        line = self._line(self.order, 3)
        with self.assertRaisesRegex(ValidationError, 'quedan 2 disponibles'), self.cr.savepoint():
            self._line(self._order(), 3)
        line.product_uom_qty = 5  # la propia línea no se cuenta
        self.assertEqual(line.product_uom_qty, 5)

    def test_cancelled_orders_ignored(self):
        first = self._line(self.order, 5)
        first.order_id.action_cancel()
        self._line(self._order(), 5)

    def test_only_discontinued_and_flag(self):
        self._line(self.order, 99, self.normal)
        self.env['ir.config_parameter'].sudo().set_param(
            'rms_product_state.limit_discontinued_stock', 'False')
        self._line(self.order, 99)

    def test_confirm_checks_again(self):
        order = self._order()
        self._line(order, 4)
        self.env['ir.config_parameter'].sudo().set_param(
            'rms_product_state.limit_discontinued_stock', 'False')
        self._line(self._order(), 4)  # se pasa mientras el interruptor está apagado
        self.env['ir.config_parameter'].sudo().set_param(
            'rms_product_state.limit_discontinued_stock', 'True')
        with self.assertRaises(ValidationError):
            order.action_confirm()

    def test_catalog_product_has_no_limit_nor_serial_check(self):
        """En catálogo: sin stock y con la serie fuera de inventario, se presupuesta."""
        tmpl = self.normal.product_tmpl_id
        tmpl.tracking = 'serial'
        lot = self.env['stock.lot'].create({
            'name': 'CAT-FUERA', 'product_id': self.normal.id, 'custom_price': 100.0,
            'company_id': self.env.company.id,
            'product_state_id': self.env.ref('rms_product_state.state_second_hand').id})
        line = self._line(self._order(), 1, self.normal)
        self.env['sale.order.line.serial'].create({
            'sale_order_line_id': line.id, 'lot_id': lot.id})
        self._line(self._order(), 500, self.normal)

    def test_discontinued_serial_must_be_in_inventory(self):
        self.product.product_tmpl_id.tracking = 'serial'
        lot = self.env['stock.lot'].create({
            'name': 'DESC-FUERA', 'product_id': self.product.id, 'custom_price': 100.0,
            'company_id': self.env.company.id,
            'product_state_id': self.env.ref('rms_product_state.state_second_hand').id})
        order = self._order()
        line = self._line(order, 1)
        vals = {'sale_order_line_id': line.id, 'lot_id': lot.id}
        with self.assertRaisesRegex(ValidationError, 'no está en el inventario'), self.cr.savepoint():
            self.env['sale.order.line.serial'].create(vals)
        self.env['stock.quant']._update_available_quantity(
            self.product, self.wh.lot_stock_id, 1.0, lot_id=lot)
        self.env['sale.order.line.serial'].create(vals)
        # Con el interruptor apagado tampoco se comprueba.
        self.env['ir.config_parameter'].sudo().set_param(
            'rms_product_state.limit_discontinued_stock', 'False')
        lot2 = lot.copy({'name': 'DESC-FUERA-2'})
        line2 = self._line(self._order(), 1)
        self.env['sale.order.line.serial'].create({
            'sale_order_line_id': line2.id, 'lot_id': lot2.id})

    def test_counts_stock_of_every_warehouse_of_the_company(self):
        """Un descontinuado no se repone: cuenta el stock de todas las naves de la empresa, no solo la del
        presupuesto."""
        other_wh = self.env['stock.warehouse'].create({
            'name': 'Nave Mallorca prueba', 'code': 'TMAL', 'company_id': self.env.company.id})
        self.env['stock.quant']._update_available_quantity(self.product, other_wh.lot_stock_id, 3.0)
        order = self._order()
        self.assertNotEqual(order.warehouse_id, other_wh)
        self._line(order, 8)  # 5 en la nave del pedido + 3 en la otra
        with self.assertRaisesRegex(ValidationError, 'quedan 0 disponibles'), self.cr.savepoint():
            self._line(self._order(), 1)

    def test_limit_param_seeded_on(self):
        """El límite viene activo: lo siembran los datos del módulo."""
        self.assertIn(
            str(self.env['ir.config_parameter'].sudo().get_param('rms_product_state.limit_discontinued_stock')).lower(),
            ('1', 'true'))

