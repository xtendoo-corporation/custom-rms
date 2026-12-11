# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCreateTwinsPerf(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.brand = cls.env['product.category'].create({
            'name': 'Marca gemelos prueba', 'rms_ref_mask': '##.###.###.##',
        })
        cls.other_brand = cls.env['product.category'].create({'name': 'Otra marca gemelos'})
        cls.article = cls.env['rms.sage.article'].create({
            'code': '4012500101',
            'name': 'ST-418N - 4-ohm 18-inch neodymium magnet driver for M3D-Sub (front)',
            'brand_categ_id': cls.brand.id,
        })

    def _wizard(self):
        return self.env['rms.sage.product.create.wizard'].create({
            'article_id': self.article.id, 'brand_id': self.brand.id,
            'reference': '40.125.001.01', 'name': self.article.name,
            'tracking_choice': 'none',
        })

    def _product(self, name, reference, brand=None):
        return self.env['product.template'].create({
            'name': name, 'default_code': reference,
            'categ_id': (brand or self.brand).id,
        })

    def test_descripciones_parecidas_no_son_gemelos(self):
        for model in ('ST-415N', 'ST-418A', 'ST-412N', 'ST-815', 'ST-818'):
            self._product(model + ' - 4-ohm 18-inch neodymium magnet driver for M3D (front)', model)
        wizard = self._wizard()
        self.assertFalse(wizard.twin_ids)
        self.assertFalse(wizard.twin_line_ids)

    def test_gemelo_por_referencia_normalizada(self):
        product = self._product('Otro nombre', '40.125.001.01')
        wizard = self._wizard()
        self.assertEqual(wizard.twin_ids, product)
        self.assertEqual(wizard.twin_line_ids.product_tmpl_id, product)

    def test_gemelo_por_modelo_y_marca(self):
        product = self._product('ST-418N - otro texto', 'REF-OTRA')
        other = self._product('ST-418N', 'REF-OTRA-MARCA', self.other_brand)
        wizard = self._wizard()
        self.assertEqual(wizard.twin_ids, product)
        self.assertNotIn(other, wizard.twin_ids)

    def test_gemelo_por_trozos_del_codigo(self):
        self.article.write({'code': 'A20-HH-TX', 'name': 'HH TX Handheld'})
        product = self._product('Astral HH TX', False)
        wizard = self._wizard()
        self.assertEqual(wizard.twin_ids, product)
