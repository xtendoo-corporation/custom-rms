from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestDiscontinuedKeepsCategory(TransactionCase):
    """Pasar a Descontinuado no cambia la categoría: la marca (raíz) y la familia se conservan."""

    def test_state_change_keeps_category(self):
        brand = self.env['product.category'].create({'name': 'Marca prueba'})
        family = self.env['product.category'].create({'name': 'Familia prueba', 'parent_id': brand.id})
        tmpl = self.env['product.template'].create({'name': 'Equipo', 'categ_id': family.id})
        tmpl.product_state_id = self.env.ref('rms_product_state.state_discontinued')
        self.assertEqual(tmpl.categ_id, family)
        tmpl.product_state_id = self.env.ref('rms_product_state.state_new')
        self.assertEqual(tmpl.categ_id, family)
        created = self.env['product.template'].create({
            'name': 'Alta descontinuada', 'categ_id': family.id,
            'product_state_id': self.env.ref('rms_product_state.state_discontinued').id})
        self.assertEqual(created.categ_id, family)
