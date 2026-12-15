from odoo.tests import tagged

from .common import DeliveryCheckCommon


@tagged('post_install', '-at_install')
class TestMoveDirection(DeliveryCheckCommon):

    def _line(self, src, dest):
        return self.env['stock.move.line'].new({
            'product_id': self.cover.id, 'location_id': src.id, 'location_dest_id': dest.id})

    def test_direction_by_locations(self):
        supplier = self.env.ref('stock.stock_location_suppliers')
        inv_loss = self.env['stock.location'].search([('usage', '=', 'inventory')], limit=1)
        deposit = self.env['stock.location'].create({
            'name': 'Depósito test', 'usage': 'transit', 'location_id': self.customers.id})
        sub = self.env['stock.location'].create({'name': 'Sub', 'location_id': self.stock.id})
        cases = [
            (supplier, self.stock, 'in'),              # compra
            (self.customers, self.stock, 'in'),        # devolución de cliente
            (deposit, self.stock, 'in'),               # DEP/VUE
            (inv_loss, self.stock, 'in'),              # ajuste positivo
            (self.stock, self.customers, 'out'),       # venta
            (self.stock, deposit, 'out'),              # DEP/ENV
            (self.stock, supplier, 'out'),             # devolución a proveedor
            (self.stock, inv_loss, 'out'),             # ajuste negativo
            (self.stock, sub, 'internal'),
            (deposit, self.customers, 'other'),        # DEP/VTA
        ]
        for src, dest, expected in cases:
            self.assertEqual(self._line(src, dest).rms_direction, expected,
                             '%s -> %s' % (src.display_name, dest.display_name))

    def test_stored_and_searchable(self):
        picking = self._picking([(self.cover, 2)])
        line = picking.move_line_ids
        self.assertEqual(line.rms_direction, 'out')
        found = self.env['stock.move.line'].search([('id', '=', line.id), ('rms_direction', '=', 'out')])
        self.assertEqual(found, line)
