from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestQuantReserved(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # estos tests presupuestan 2ª Mano suelta: el bloqueo tiene su propio test (test_second_hand_pack)
        cls.env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente apartado'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo apartado', 'list_price': 100.0,
            'is_storable': True, 'tracking': 'serial'})
        cls.location = cls.env['stock.warehouse'].search([], limit=1).lot_stock_id
        state = cls.env.ref('rms_product_state.state_second_hand')
        cls.lots = cls.env['stock.lot']
        for i in range(4):
            lot = cls.env['stock.lot'].create({
                'name': 'AP-%d' % i, 'product_id': cls.product.id,
                'company_id': cls.env.company.id, 'product_state_id': state.id,
                'custom_price': 100.0})
            cls.env['stock.quant']._update_available_quantity(cls.product, cls.location, 1.0, lot_id=lot)
            cls.lots |= lot
        cls.order = cls.env['sale.order'].create({'partner_id': cls.partner.id, 'user_id': cls.env.uid})
        line = cls.env['sale.order.line'].create({
            'order_id': cls.order.id, 'product_id': cls.product.id, 'product_uom_qty': 1})
        cls.env['sale.order.line.serial'].create({'sale_order_line_id': line.id, 'lot_id': cls.lots[0].id})

    def _quants(self):
        return self.env['stock.quant'].search([('lot_id', 'in', self.lots.ids)])

    def test_columns_and_filter(self):
        quants = self._quants()
        reserved = quants.filtered('rms_reserved_order_id')
        self.assertEqual(reserved.lot_id, self.lots[0])
        self.assertEqual(reserved.rms_reserved_order_id, self.order)
        self.assertEqual(reserved.rms_reserved_user_id, self.env.user)
        found = self.env['stock.quant'].search([
            ('lot_id', 'in', self.lots.ids), ('rms_reserved_order_id', '!=', False)])
        self.assertEqual(found, reserved)
        free = self.env['stock.quant'].search([
            ('lot_id', 'in', self.lots.ids), ('rms_reserved_order_id', '=', False)])
        self.assertEqual(free.lot_id, self.lots[1:])

    def test_cancelled_order_releases(self):
        self.order.action_cancel()
        self.assertFalse(self._quants().filtered('rms_reserved_order_id'))

    def test_no_n_plus_one(self):
        quants = self._quants()
        quants.invalidate_recordset()
        with self.assertQueryCount(__system__=8):
            quants.mapped('rms_reserved_order_id')
            quants.mapped('rms_reserved_user_id')

    def test_reserved_filter_is_its_own_group(self):
        """«Apartadas» no se combina con OR con «Ubicaciones internas»: va tras un separador."""
        from lxml import etree
        view = self.env['stock.quant'].get_view(view_type='search')
        arch = etree.fromstring(view['arch'])
        node = arch.xpath("//filter[@name='rms_reserved']")[0]
        prev = node.getprevious()
        self.assertEqual(prev.tag, 'separator')
        nxt = node.getnext()
        self.assertTrue(nxt is None or nxt.tag == 'separator')
