# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReferencePreservation(TransactionCase):

    def test_only_real_reference_changes_are_preserved(self):
        Product = self.env['product.product']
        Alias = self.env['rms.product.scan.alias']
        first = Product.create({'name': 'Referencia primera', 'default_code': 'OLD-FIRST'})
        second = Product.create({'name': 'Referencia segunda', 'default_code': 'NEW-REF'})
        (first | second).write({'default_code': 'NEW-REF'})
        self.assertEqual(Alias.search_count([('product_tmpl_id', '=', first.product_tmpl_id.id),
                                             ('code_normalized', '=', 'OLDFIRST')]), 1)
        self.assertFalse(Alias.search([('product_tmpl_id', '=', second.product_tmpl_id.id)]))

        empty = Product.create({'name': 'Sin referencia'})
        empty.write({'default_code': 'FIRST-REF'})
        empty.write({'default_code': False})
        self.assertFalse(Alias.search([('product_tmpl_id', '=', empty.product_tmpl_id.id)]))

        attribute = self.env['product.attribute'].create({
            'name': 'Referencia variante', 'create_variant': 'always',
            'value_ids': [(0, 0, {'name': 'Una'}), (0, 0, {'name': 'Otra'})],
        })
        template = self.env['product.template'].create({
            'name': 'Varias referencias',
            'attribute_line_ids': [(0, 0, {
                'attribute_id': attribute.id, 'value_ids': [(6, 0, attribute.value_ids.ids)],
            })],
        })
        variants = template.product_variant_ids.sorted('id')
        self.assertEqual(len(variants), 2)
        variants[0].default_code = 'VAR-ONE'
        variants[1].default_code = 'VAR-TWO'
        template.write({'default_code': 'IGNORED-VARIANT-REF'})
        self.assertFalse(Alias.search([('product_tmpl_id', '=', template.id)]))
        self.assertEqual(variants.mapped('default_code'), ['VAR-ONE', 'VAR-TWO'])
