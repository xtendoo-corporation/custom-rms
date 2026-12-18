from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestDemoDelivery(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.st = {c: cls.env.ref('rms_product_state.state_' + c)
                  for c in ('new', 'demo', 'ex_demo', 'second_hand')}
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente entrega'})
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo entrega', 'list_price': 100.0,
            'is_storable': True, 'tracking': 'serial'})
        cls.wh = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.lots = {}
        for code in ('demo', 'ex_demo', 'second_hand', 'new'):
            lot = cls.env['stock.lot'].create({
                'name': 'EN-' + code, 'product_id': cls.product.id,
                'company_id': cls.env.company.id, 'product_state_id': cls.st[code].id})
            cls.env['stock.quant']._update_available_quantity(cls.product, cls.wh.lot_stock_id, 1.0, lot_id=lot)
            cls.lots[code] = lot

    def _confirmed_picking(self, qty=1):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': qty})
        order.action_confirm()
        return order.picking_ids

    def test_reservation_only_new_without_serial(self):
        picking = self._confirmed_picking(qty=1)
        picking.action_assign()
        self.assertEqual(picking.move_line_ids.lot_id, self.lots['new'])

    def test_reservation_never_takes_non_new_when_short(self):
        picking = self._confirmed_picking(qty=3)  # solo hay 1 Nuevo
        picking.action_assign()
        self.assertEqual(picking.move_line_ids.lot_id, self.lots['new'])

    def test_manual_demo_blocked(self):
        picking = self._confirmed_picking()
        move = picking.move_ids
        with self.assertRaisesRegex(ValidationError, 'Demo'), self.cr.savepoint():
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': self.product.id,
                'lot_id': self.lots['demo'].id, 'quantity': 1,
                'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id})

    def test_internal_move_keeps_demo_allowed(self):
        lot = self.lots['demo']
        dest = self.env['stock.location'].create({
            'name': 'Sala demo', 'usage': 'internal', 'location_id': self.wh.view_location_id.id})
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.wh.int_type_id.id,
            'location_id': self.wh.lot_stock_id.id, 'location_dest_id': dest.id})
        move = self.env['stock.move'].create({
            'product_id': self.product.id, 'product_uom_qty': 1, 'picking_id': picking.id,
            'location_id': self.wh.lot_stock_id.id, 'location_dest_id': dest.id})
        picking.action_confirm()
        self.env['stock.move.line'].create({
            'move_id': move.id, 'picking_id': picking.id, 'product_id': self.product.id,
            'lot_id': lot.id, 'quantity': 1,
            'location_id': self.wh.lot_stock_id.id, 'location_dest_id': dest.id})

    def test_state_history_and_days_in_demo(self):
        lot = self.lots['new']
        self.assertEqual(lot.rms_days_in_demo, 0)
        lot.product_state_id = self.st['demo']
        hist = lot.state_history_ids
        self.assertEqual((hist.from_state_id, hist.to_state_id, hist.user_id),
                         (self.st['new'], self.st['demo'], self.env.user))
        hist.date = fields.Datetime.now() - timedelta(days=12)
        lot.invalidate_recordset(['rms_days_in_demo'])
        self.assertEqual(lot.rms_days_in_demo, 12)
        lot.product_state_id = self.st['ex_demo']
        self.assertEqual(len(lot.state_history_ids), 2)
        self.assertEqual(lot.rms_days_in_demo, 0)
