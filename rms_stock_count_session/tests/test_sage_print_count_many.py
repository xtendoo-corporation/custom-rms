# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSagePrintCountMany(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.session = cls.env['rms.stock.count.session'].create({'location_id': warehouse.lot_stock_id.id})
        Operator = cls.env['rms.stock.count.operator']
        cls.operator = Operator.browse(Operator.scanner_join(cls.session.id, 'Etiquetas')['operator']['id'])
        cls.Scan = cls.env['rms.stock.count.scan']
        brand = cls.env['product.category'].create({'name': 'RMSTEST Etiquetas Brand'})
        cls.product = cls.env['product.product'].create({
            'name': 'EQUIPO ETIQUETAS', 'categ_id': brand.id, 'is_storable': True, 'tracking': 'serial',
        })
        cls.untracked = cls.env['product.product'].create({
            'name': 'CABLE ETIQUETAS', 'categ_id': brand.id, 'is_storable': True, 'tracking': 'none',
        })
        cls.snapshot = cls.env['rms.sage.snapshot'].create({
            'name': 'Etiquetas test', 'brand_categ_id': brand.id, 'sage_company_code': '02',
        })

    def _sage(self, serial, product):
        return self.env['rms.sage.stock.line'].create({
            'snapshot_id': self.snapshot.id, 'is_current': True, 'warehouse_code': 'A.7',
            'article_code': 'ETIQUETAS', 'model_code': 'ETIQUETAS', 'serial': serial,
            'product_id': product.id, 'state': 'nuevo', 'match_state': 'ok',
        })

    def test_three_valid_lines_print_one_pdf(self):
        lines = [self._sage('MULTI-%s' % n, self.product) for n in range(3)]
        result = self.operator.scanner_sage_print_and_count_many([line.id for line in lines])
        self.assertEqual(result['counted'], 3)
        self.assertEqual(result['errors'], [])
        scans = self.Scan.browse([scan['id'] for scan in result['scans']])
        self.assertEqual(len(scans), 3)
        self.assertEqual(scans.mapped('lot_name'), [line.serial for line in lines])
        self.assertEqual(len(scans.mapped('lot_id')), 3)
        self.assertEqual(result['action']['tag'], 'rms_print_label')
        self.assertIn('/%s?' % ','.join(str(scan.lot_id.id) for scan in scans), result['action']['params']['url'])

    def test_invalid_line_does_not_prevent_other_lines(self):
        lines = [self._sage('PARTIAL-1', self.product), self._sage('PARTIAL-BAD', self.untracked),
                 self._sage('PARTIAL-2', self.product)]
        result = self.operator.scanner_sage_print_and_count_many([line.id for line in lines])
        self.assertEqual(result['counted'], 2)
        self.assertEqual(len(result['scans']), 2)
        self.assertEqual(len(result['errors']), 1)
        self.assertEqual(result['errors'][0]['line_id'], lines[1].id)
        self.assertEqual(result['errors'][0]['serial'], lines[1].serial)
        self.assertTrue(result['errors'][0]['message'])
        self.assertEqual(self.Scan.search_count([
            ('session_id', '=', self.session.id), ('lot_name', '=', lines[1].serial),
        ]), 0)

    def test_all_invalid_lines_raise(self):
        lines = [self._sage('INVALID-%s' % n, self.untracked) for n in range(2)]
        with self.assertRaises(UserError):
            self.operator.scanner_sage_print_and_count_many([line.id for line in lines])
        self.assertEqual(self.Scan.search_count([
            ('session_id', '=', self.session.id), ('lot_name', 'in', [line.serial for line in lines]),
        ]), 0)
