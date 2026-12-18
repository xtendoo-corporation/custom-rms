from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestDiscontinuedCateg(TransactionCase):
    """Descontinuado => categoría «Descatalogado / {MARCA}»; al volver a catálogo, la anterior."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Categ = cls.env['product.category']
        cls.brand = Categ.create({'name': 'MarcaTest'})
        cls.family = Categ.create({'name': 'Familia 1', 'parent_id': cls.brand.id})
        cls.discontinued = cls.env.ref('rms_product_state.state_discontinued')
        cls.new = cls.env.ref('rms_product_state.state_new')
        cls.product = cls.env['product.template'].create({
            'name': 'Equipo marca', 'categ_id': cls.family.id, 'list_price': 1000.0})

    def _target(self, brand_name='MarcaTest'):
        return self.env['product.category'].search([
            ('name', '=', brand_name), ('parent_id.name', '=', 'Descatalogado'),
            ('parent_id.parent_id', '=', False)])

    def test_moves_to_discontinued_brand_and_restores(self):
        self.assertFalse(self._target())
        self.product.product_state_id = self.discontinued
        target = self._target()
        self.assertEqual(len(target), 1)
        self.assertEqual(self.product.categ_id, target)
        self.assertEqual(target.complete_name, 'Descatalogado / MarcaTest')
        self.assertEqual(self.product.rms_prev_categ_id, self.family)
        self.product.product_state_id = self.new
        self.assertEqual(self.product.categ_id, self.family)
        self.assertFalse(self.product.rms_prev_categ_id)

    def test_category_is_reused_and_parent_created_once(self):
        other = self.env['product.template'].create({
            'name': 'Otro', 'categ_id': self.brand.id, 'product_state_id': self.discontinued.id})
        self.product.product_state_id = self.discontinued
        self.assertEqual(other.categ_id, self.product.categ_id)
        self.assertEqual(other.rms_prev_categ_id, self.brand)
        parents = self.env['product.category'].search([
            ('name', '=', 'Descatalogado'), ('parent_id', '=', False)])
        self.assertEqual(len(parents), 1)

    def test_created_directly_as_discontinued(self):
        tmpl = self.env['product.template'].create({
            'name': 'Nace descontinuado', 'categ_id': self.family.id,
            'product_state_id': self.discontinued.id})
        self.assertEqual(tmpl.categ_id.complete_name, 'Descatalogado / MarcaTest')

    def test_already_in_discontinued_categ_is_untouched(self):
        self.product.product_state_id = self.discontinued
        target = self.product.categ_id
        self.product.product_state_id = self.new
        self.product.categ_id = target          # (cargado así desde Sage)
        self.product.product_state_id = self.discontinued
        self.assertEqual(self.product.categ_id, target)
        self.assertFalse(self.product.rms_prev_categ_id)
        self.product.product_state_id = self.new
        self.assertEqual(self.product.categ_id, target)   # sin categoría guardada no se inventa nada

    def test_new_category_inherits_valuation_properties(self):
        self.family.property_cost_method = 'fifo'
        self.product.product_state_id = self.discontinued
        self.assertEqual(self.product.categ_id.property_cost_method, 'fifo')

    def test_pricelist_discontinued_rule_replaces_family_rule(self):
        """La regla de la categoría Descatalogado sustituye a la de la familia (no se acumulan)."""
        self.env['ir.config_parameter'].set_param('rms_product_state.limit_discontinued_stock', False)
        self.product.product_state_id = self.discontinued
        disc_categ = self.product.categ_id
        pricelist = self.env['product.pricelist'].create({
            'name': 'Tarifa descatalogados',
            'item_ids': [
                (0, 0, {'applied_on': '2_product_category', 'categ_id': self.family.id,
                        'compute_price': 'percentage', 'percent_price': 10.0, 'discount1': 10.0}),
                (0, 0, {'applied_on': '2_product_category', 'categ_id': disc_categ.id,
                        'compute_price': 'percentage', 'percent_price': 35.0, 'discount1': 35.0}),
            ]})
        partner = self.env['res.partner'].create({'name': 'Cliente desc'})
        order = self.env['sale.order'].create({'partner_id': partner.id, 'pricelist_id': pricelist.id})

        def line():
            return self.env['sale.order.line'].create({
                'order_id': order.id, 'product_id': self.product.product_variant_id.id,
                'product_uom_qty': 1})
        l1 = line()
        self.assertEqual((l1.discount1, l1.discount2, l1.discount3), (35.0, 0.0, 0.0))
        self.assertAlmostEqual(l1.price_subtotal, 650.0)
        self.product.product_state_id = self.new       # de vuelta: vuelve el de la familia
        l2 = line()
        self.assertEqual((l2.discount1, l2.discount2, l2.discount3), (10.0, 0.0, 0.0))
