# -*- coding: utf-8 -*-
"""Origen de las lecturas, confirmación de Sage y producto de un solo uso."""

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestScannerImprovements(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['stock.warehouse'].create({
            'name': 'Mejoras RMS7', 'code': 'RMS7', 'company_id': cls.company.id,
        })
        cls.brand = cls.env['product.category'].create({'name': 'Marca mejoras escáner'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo mejoras', 'default_code': 'MEJ-EQUIPO',
            'barcode': '9876543211234', 'categ_id': cls.brand.id,
            'is_storable': True, 'tracking': 'serial',
        })
        cls.other = cls.env['product.product'].create({
            'name': 'Otro equipo mejoras', 'default_code': 'MEJ-OTRO',
            'categ_id': cls.brand.id, 'is_storable': True, 'tracking': 'serial',
        })
        cls.snapshot = cls.env['rms.sage.snapshot'].create({
            'name': 'Mejoras 01', 'brand_categ_id': cls.brand.id,
            'sage_company_code': '01', 'company_id': cls.company.id,
        })
        cls.line = cls.env['rms.sage.stock.line'].sudo().create({
            'snapshot_id': cls.snapshot.id, 'is_current': True,
            'warehouse_code': 'A.7', 'article_code': cls.product.default_code,
            'model_code': cls.product.default_code, 'article_name': cls.product.name,
            'serial': 'EAWN01014', 'quantity': 1, 'product_id': cls.product.id,
            'state': 'nuevo', 'match_state': 'ok',
        })
        cls.env['rms.sage.warehouse']._setup_default_links()
        cls.session = cls.env['rms.stock.count.session'].create({
            'location_id': cls.warehouse.lot_stock_id.id,
        })
        cls.Operator = cls.env['rms.stock.count.operator']
        cls.Scan = cls.env['rms.stock.count.scan']
        cls.operator = cls._join('Ana mejoras')

    @classmethod
    def _join(cls, name):
        return cls.Operator.browse(cls.Operator.scanner_join(cls.session.id, name)['operator']['id'])

    def _scan(self, code, source='scanner', operator=None, uid=False):
        operator = operator or self.operator
        result = self.Scan.scanner_register_batch(operator.id, [code], uid, source=source)
        return result['results'][0]

    def _suggested(self, source, operator=None):
        result = self._scan('EAWN0104', source, operator)
        self.assertEqual(result['scan']['match']['state'], 'suggested')
        return self.Scan.browse(result['scan']['id'])

    def test_manual_uppercase_and_scanner_preserves_case(self):
        self.operator.scanner_set_product(self.product.id)
        manual = self._scan(' eayz01034 ', 'manual', uid='manual')
        scan = self.Scan.browse(manual['scan']['id'])
        self.assertEqual((scan.source, scan.code, scan.lot_name), ('manual', 'EAYZ01034', 'EAYZ01034'))
        resent = self._scan(' eayz01034 ', 'manual', uid='manual')
        self.assertEqual(resent['status'], 'resent')
        self.assertEqual(resent['scan']['source'], 'manual')
        other = self._join('Luis mejoras')
        other.scanner_set_product(self.product.id)
        scan = self.Scan.browse(self._scan('eayz01034', 'scanner', other)['scan']['id'])
        self.assertEqual((scan.source, scan.code, scan.lot_name), ('scanner', 'eayz01034', 'eayz01034'))

    def test_manual_confirmation_defaults_to_sage_and_updates_peers(self):
        other = self._join('Luis mejoras')
        scan = self._suggested('manual')
        peer = self._suggested('scanner', other)
        lot = self.env['stock.lot'].create({'name': self.line.serial, 'product_id': self.product.id,
                                             'company_id': self.company.id})
        result = scan.scanner_match_confirm(False, self.operator.id)
        self.assertEqual(result['status'], 'confirmed')
        for reading in (scan, peer):
            self.assertEqual(reading.lot_name, self.line.serial)
            self.assertEqual(reading.serial_normalized, self.line.serial_normalized)
            self.assertEqual(reading.lot_id, lot)
            self.assertFalse(reading.is_new_lot)
            self.assertEqual(reading.code, 'EAWN0104')
        self.assertIn('EAWN0104', scan.message)
        self.assertIn('Sage', scan.message)
        again = scan.scanner_match_confirm(False, self.operator.id, keep='label')
        self.assertEqual(again['status'], 'confirmed')
        self.assertEqual(scan.lot_name, self.line.serial)

    def test_manual_confirmation_can_keep_label(self):
        scan = self._suggested('manual')
        scan.scanner_match_confirm(False, self.operator.id, keep='label')
        self.assertEqual(scan.lot_name, 'EAWN0104')
        self.assertEqual(scan.serial_normalized, 'EAWN0104')

    def test_scanner_confirmation_defaults_to_label(self):
        scan = self._suggested('scanner')
        scan.scanner_match_confirm(False, self.operator.id)
        self.assertEqual(scan.lot_name, 'EAWN0104')

    def test_scanner_confirmation_can_keep_sage_and_find_lot(self):
        lot = self.env['stock.lot'].create({'name': self.line.serial, 'product_id': self.product.id,
                                             'company_id': self.company.id})
        scan = self._suggested('scanner')
        scan.scanner_match_confirm(False, self.operator.id, keep='sage')
        self.assertEqual(scan.lot_name, self.line.serial)
        self.assertEqual(scan.serial_normalized, self.line.serial_normalized)
        self.assertEqual(scan.lot_id, lot)
        self.assertFalse(scan.is_new_lot)

    def test_rereading_label_after_keeping_sage_is_the_same_unit(self):
        scan = self._suggested('scanner')
        scan.scanner_match_confirm(False, self.operator.id, keep='sage')
        other = self._join('Luis mejoras')
        again = self.Scan.browse(self._scan('EAWN0104', 'scanner', other)['scan']['id'])
        self.assertEqual(again.scan_type, 'serial')
        self.assertEqual(again.product_id, self.product)
        self.assertEqual(again.lot_name, self.line.serial)
        self.assertEqual(again.serial_normalized, self.line.serial_normalized)

    def test_chosen_product_is_used_once(self):
        self.operator.scanner_set_product(self.product.id)
        first = self._scan('UNICO-405001')
        self.assertEqual(self.Scan.browse(first['scan']['id']).product_id, self.product)
        self.assertFalse(self.operator.current_product_id)
        self.assertFalse(self.operator.product_explicit)
        second = self._scan('OTRO-806002')
        self.assertEqual(second['scan']['type'], 'unknown')
        self.assertFalse(self.Scan.browse(second['scan']['id']).product_id)

    def test_pinned_product_is_reused(self):
        self.operator.scanner_set_product(self.product.id)
        self.operator.scanner_pin_product(True)
        for code in ('UNICO-405001', 'OTRO-806002'):
            scan = self.Scan.browse(self._scan(code)['scan']['id'])
            self.assertEqual(scan.product_id, self.product)
        self.assertEqual(self.operator.current_product_id, self.product)
        self.assertTrue(self.operator.product_pinned)

    def test_read_product_is_reused(self):
        self.assertEqual(self._scan(self.product.barcode)['status'], 'product_ref')
        for code in ('UNICO-405001', 'OTRO-806002'):
            scan = self.Scan.browse(self._scan(code)['scan']['id'])
            self.assertEqual(scan.product_id, self.product)
        self.assertEqual(self.operator.current_product_id, self.product)

    def test_assign_product_to_existing_reading_preserves_current(self):
        scan = self.Scan.browse(self._scan('DESCONOCIDO-705003')['scan']['id'])
        self.operator.scanner_set_product(self.product.id)
        self.operator.scanner_pin_product(True)
        scan.scanner_assign_product(self.other.id)
        self.assertEqual(scan.product_id, self.other)
        self.assertEqual(self.operator.current_product_id, self.product)
        self.assertTrue(self.operator.product_pinned)

    def test_assign_product_does_not_leave_it_selected(self):
        scan = self.Scan.browse(self._scan('DESCONOCIDO-705003')['scan']['id'])
        scan.scanner_assign_product(self.other.id)
        self.assertEqual(scan.product_id, self.other)
        self.assertFalse(self.operator.current_product_id)

    def test_quantity_count_preserves_single_use_and_pinned_product(self):
        cable = self.env['product.product'].create({
            'name': 'Cable mejoras', 'default_code': 'MEJ-CABLE',
            'is_storable': True, 'tracking': 'none',
        })
        state = self.env.ref('rms_product_state.state_new')
        self.operator.scanner_set_product(self.product.id)
        self.operator.scanner_qty_count(cable.id, 2, state.id, False, 'cantidad-1')
        self.assertEqual(self.operator.current_product_id, self.product)
        self.assertFalse(self.operator.product_pinned)
        self.assertEqual(self.Scan.browse(self._scan('UNICO-405001')['scan']['id']).product_id, self.product)
        self.assertFalse(self.operator.current_product_id)
        self.operator.scanner_set_product(self.product.id)
        self.operator.scanner_pin_product(True)
        self.operator.scanner_qty_count(cable.id, 3, state.id, False, 'cantidad-2')
        self.assertEqual(self.operator.current_product_id, self.product)
        self.assertTrue(self.operator.product_pinned)
