# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSageSnapshotTotals(TransactionCase):

    def test_totals_recomputed_after_match(self):
        brand = self.env['product.category'].create({'name': 'RMSTEST Totals Brand'})
        snapshot = self.env['rms.sage.snapshot'].create({
            'name': 'Totals test', 'brand_categ_id': brand.id, 'sage_company_code': '02',
        })
        lines = self.env['rms.sage.stock.line'].create([
            {
                'snapshot_id': snapshot.id, 'warehouse_code': 'A.7',
                'article_code': 'TOTALS', 'model_code': 'TOTALS',
                'quantity': quantity, 'cost': cost, 'match_state': match_state,
            }
            for quantity, cost, match_state in [
                (1, 10, 'ok'), (2, 0, 'ambiguo'), (3, 5, 'sin_producto'),
            ]
        ])
        self.assertEqual(snapshot.line_count, 3)
        self.assertEqual(snapshot.unit_count, 6)
        self.assertEqual(snapshot.unmatched_count, 2)
        self.assertEqual(snapshot.total_cost, 25)

        lines[1].write({'match_state': 'ok'})
        self.assertEqual(snapshot.unmatched_count, 1)
