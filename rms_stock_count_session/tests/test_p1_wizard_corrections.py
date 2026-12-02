# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestP1WizardCorrections(TransactionCase):

    def test_creation_only_maps_same_article_and_brand(self):
        brand_a = self.env['product.category'].create({'name': 'Brand Wizard A'})
        brand_b = self.env['product.category'].create({'name': 'Brand Wizard B'})
        Article = self.env['rms.sage.article']
        article = Article.create({'code': 'SONY-WIZ123', 'name': 'Equipo A', 'brand_categ_id': brand_a.id})
        demo = Article.create({'code': 'D-SONY-WIZ123', 'name': 'Demo A', 'brand_categ_id': brand_a.id})
        other = Article.create({'code': 'DIG-WIZ123', 'name': 'Equipo B', 'brand_categ_id': brand_b.id})
        Snapshot = self.env['rms.sage.snapshot']
        snap_a = Snapshot.create({'name': 'A', 'brand_categ_id': brand_a.id})
        snap_b = Snapshot.create({'name': 'B', 'brand_categ_id': brand_b.id})
        Line = self.env['rms.sage.stock.line']
        line_a = Line.create({'snapshot_id': snap_a.id, 'warehouse_code': 'AL1', 'article_code': demo.code, 'model_code': 'WIZ123'})
        line_b = Line.create({'snapshot_id': snap_b.id, 'warehouse_code': 'AL1', 'article_code': other.code, 'model_code': 'WIZ123'})
        template = self.env['rms.sage.product.prepare']._create_from_article(article, reference='WIZ-UNIQUE')
        Map = self.env['rms.sage.article.map']
        self.assertEqual(Map.search([('article_code', '=', demo.code_normalized)]).product_tmpl_id, template)
        self.assertEqual(line_a.product_id.product_tmpl_id, template)
        self.assertFalse(Map.search([('article_code', '=', other.code_normalized)]))
        self.assertFalse(line_b.product_id)

    def test_duplicate_reference_detects_individual_variant(self):
        reviewer = new_test_user(self.env, 'p1_variant_reviewer', groups='rms_stock_count_session.group_product_reviewer')
        attribute = self.env['product.attribute'].create({'name': 'P1 Color'})
        values = self.env['product.attribute.value'].create([
            {'name': 'P1 Red', 'attribute_id': attribute.id},
            {'name': 'P1 Blue', 'attribute_id': attribute.id},
        ])
        template = self.env['product.template'].create({
            'name': 'Variantes P1',
            'attribute_line_ids': [(0, 0, {'attribute_id': attribute.id, 'value_ids': [(6, 0, values.ids)]})],
        })
        self.assertEqual(len(template.product_variant_ids), 2)
        template.product_variant_ids[0].default_code = 'P1-VARIANT-991'
        self.assertFalse(template.default_code)
        article = self.env['rms.sage.article'].create({'code': 'P1-NEW-991', 'name': 'Nuevo P1'})
        wizard = self.env['rms.sage.product.create.wizard'].with_user(reviewer).create({
            'article_id': article.id, 'reference': 'p1.variant.991', 'name': 'Nuevo P1', 'tracking_choice': 'none'})
        with self.assertRaises(UserError):
            wizard.action_create()
