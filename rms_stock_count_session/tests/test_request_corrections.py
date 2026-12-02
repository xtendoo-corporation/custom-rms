# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestRequestCorrections(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.worker = new_test_user(cls.env, 'request_fix_worker', groups='stock.group_stock_user')
        cls.reviewer = new_test_user(cls.env, 'request_fix_reviewer', groups='rms_stock_count_session.group_product_reviewer')
        warehouse = cls.env['stock.warehouse'].create({'name': 'REQUEST FIX', 'code': 'RQFX'})
        cls.session = cls.env['rms.stock.count.session'].create({'location_id': warehouse.lot_stock_id.id})
        Operator = cls.env['rms.stock.count.operator']
        cls.operator = Operator.browse(Operator.scanner_join(cls.session.id, 'Operario')['operator']['id'])
        cls.article = cls.env['rms.sage.article'].create({'code': 'FIX-001', 'name': 'Unidad', 'brand_name': 'Fix'})

    def _scan(self, code, **values):
        vals = {'session_id': self.session.id, 'operator_id': self.operator.id,
                'code': code, 'lot_name': code, 'scan_type': 'unknown'}
        vals.update(values)
        return self.env['rms.stock.count.scan'].create(vals)

    def test_select_unclaimed_reading_and_state(self):
        first = self._scan('SERIAL-001')
        second = self._scan('SERIAL-002')
        operator = self.operator.with_user(self.worker)
        result = operator.scanner_catalog_request(self.article.id, scan_id=first.id)
        request = first.product_request_id
        self.assertTrue(request)
        self.assertIn('state', result)
        self.assertFalse(result['state']['product'])
        self.assertEqual(result['state']['operator']['id'], self.operator.id)
        operator.scanner_catalog_request(note='Otro artículo', scan_id=first.id)
        self.assertEqual(first.product_request_id, request)
        self.assertFalse(second.product_request_id)
        operator.scanner_catalog_request(note='Tercer artículo')
        self.assertTrue(second.product_request_id)
        self.assertEqual(first.product_request_id, request)

    def test_resolve_duplicates_and_closed_sessions(self):
        first = self._scan('SN123456')
        duplicate = self._scan('SN-123456')
        self.operator.with_user(self.worker).scanner_catalog_request(self.article.id, scan_id=first.id)
        request = first.product_request_id
        duplicate.product_request_id = request
        warehouse = self.env['stock.warehouse'].create({'name': 'CLOSED REQUEST', 'code': 'RQCL'})
        session = self.env['rms.stock.count.session'].create({'location_id': warehouse.lot_stock_id.id})
        operator = self.env['rms.stock.count.operator'].create({'name': 'Otro', 'session_id': session.id})
        closed = self._scan('CLOSED123', session_id=session.id, operator_id=operator.id, product_request_id=request.id)
        open_session = self.env['rms.stock.count.session'].create({'location_id': warehouse.lot_stock_id.id})
        open_operator = self.env['rms.stock.count.operator'].browse(
            self.env['rms.stock.count.operator'].scanner_join(open_session.id, 'Otro abierto')['operator']['id'])
        cross_session = self._scan('SN123456', session_id=open_session.id,
                                   operator_id=open_operator.id, product_request_id=request.id)
        product = self.env['product.template'].create({'name': 'Serial', 'tracking': 'serial'})
        request.with_user(self.reviewer)._resolve_product(product)
        self.assertEqual(first.product_id, product.product_variant_id)
        self.assertFalse(duplicate.product_id)
        self.assertIn('ya está leído', duplicate.message)
        self.assertFalse(closed.product_id)
        self.assertFalse(cross_session.product_id)
        self.assertIn('ya está leído', cross_session.message)
        self.assertTrue(any(session.name in (m.body or '') and '1 lectura' in (m.body or '') for m in request.message_ids))

    def test_shared_user_rejected(self):
        portal = new_test_user(self.env, 'request_fix_portal', groups='base.group_portal')
        self.assertTrue(portal.share)
        with self.assertRaises(AccessError):
            self.operator.with_user(portal).scanner_catalog_request(self.article.id)

    def test_unique_collision_reuses_pending_request(self):
        Request = self.env['rms.sage.product.request'].sudo()
        request = Request.create({'article_id': self.article.id, 'session_id': self.session.id,
                                  'article_name': self.article.name})
        model = type(Request)
        original = model.search
        calls = []

        def search(records, domain, *args, **kwargs):
            if not calls and ('article_id', '=', self.article.id) in domain:
                calls.append(True)
                return records.browse()
            return original(records, domain, *args, **kwargs)

        with patch.object(model, 'search', search):
            result = self.operator.with_user(self.worker).scanner_catalog_request(self.article.id)
        self.assertEqual(result['status'], 'requested')
        self.assertEqual(self.operator.current_product_request_id, request)
        self.assertEqual(Request.search_count([('article_id', '=', self.article.id), ('state', '=', 'pending')]), 1)
