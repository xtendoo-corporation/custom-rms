from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_deposit_sale import DepositSaleCommon


@tagged('post_install', '-at_install')
class TestDepositSerialPick(DepositSaleCommon):
    """Elegir con casillas los nº de serie que el cliente tiene en depósito (vuelta y venta)."""

    def _pick_rows(self, picking):
        action = picking.action_rms_pick_serials()
        self.assertEqual(action['res_model'], 'rms.deposit.serial.wizard')
        self.assertEqual(action['target'], 'new')
        return self.env['rms.deposit.serial.wizard'].browse(action['res_id']).line_ids

    def _open_return(self, cession):
        action = cession.action_rms_pick_return_serials()
        picking = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.assertEqual(len(picking), 1)
        return picking, self.env['rms.deposit.serial.wizard'].browse(action['res_id']).line_ids

    def test_01_vuelta_lista_solo_series_del_deposito_y_marca_todos(self):
        loc, _route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        cession.rms_picking_ids.move_line_ids.write({'date': fields.Datetime.now() - timedelta(days=9)})
        self.env.invalidate_all()
        back, rows = self._open_return(cession)
        self.assertEqual(rows.lot_id, self.lots)  # solo series; el cable por cantidad no sale
        self.assertEqual(set(rows.mapped('days_out')), {9})
        self.assertTrue(all(rows.mapped('date_out')))
        self.assertFalse(any(rows.mapped('already_read')))
        result = rows.action_add_to_picking()
        self.assertEqual(result['params']['type'], 'success')
        self.assertEqual(result['params']['next']['tag'], 'rms_stock_delivery_check.checklist')
        self.assertEqual(back.rms_check_scan_ids.filtered(lambda s: s.result == 'ok').lot_id, self.lots)
        self.assertEqual(back.rms_check_state, 'in_progress')

    def test_02_vuelta_parcial_y_lo_leido_no_se_repite(self):
        loc, _route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        back, rows = self._open_return(cession)
        rows.filtered(lambda r: r.lot_id in self.lots[:2]).action_add_to_picking()
        self.assertEqual(len(back.rms_check_scan_ids), 2)
        # reabrir: lo leído sale marcado y ya no se puede volver a añadir
        rows = self._pick_rows(back)
        self.assertEqual(rows.filtered('already_read').lot_id, self.lots[:2])
        with self.assertRaises(UserError):
            rows.filtered('already_read').action_add_to_picking()
        # el tecleo/escaneo de siempre sigue valiendo con el resto
        back.rms_check_scan('T-3')
        self.assertEqual(len(back.rms_check_scan_ids.filtered(lambda s: s.result == 'ok')), 3)
        self.assertEqual(self._pick_rows(back).filtered('already_read').lot_id, self.lots)

    def test_03_vuelta_termina_y_valida(self):
        loc, _route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        back, rows = self._open_return(cession)
        rows.filtered(lambda r: r.lot_id in self.lots[:2]).action_add_to_picking()
        back.rms_check_set_qty(back.move_ids.filtered(lambda m: m.product_id == self.plain).id, 4)
        back.rms_check_finish()
        back.rms_check_validate()
        self.assertEqual(back.state, 'done')
        self.assertEqual(cession.rms_deposit_state, 'partial')
        self.assertEqual(set(self.env['stock.quant'].search([
            ('location_id', '=', loc.id), ('quantity', '>', 0), ('lot_id', '!=', False)]).lot_id.mapped('name')),
            {'T-3'})

    def test_04_venta_desde_deposito_no_pasa_de_lo_pedido(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        order = self._sell(route, self.serial, 2)
        pick = order.picking_ids
        self.assertTrue(pick.rms_can_pick_serials)
        rows = self._pick_rows(pick)
        self.assertEqual(rows.lot_id, self.lots)
        result = rows.action_add_to_picking()  # «marcar todos»: 3 marcadas, el pedido pide 2
        self.assertEqual(result['params']['type'], 'warning')
        counted = pick.rms_check_scan_ids.filtered(lambda s: s.result == 'ok')
        self.assertEqual(counted.lot_id, self.lots[:2])  # entran las más antiguas
        self.assertEqual(pick.rms_check_finish()['status'], 'ready')
        pick.rms_check_validate()
        self.assertEqual(pick.state, 'done')
        self.assertEqual(order.order_line.qty_delivered, 2)
        self.assertEqual(cession.rms_out_count, 5)

    def test_05_solo_en_vuelta_o_venta_de_deposito(self):
        picking = self._picking_plain()
        self.assertFalse(picking.rms_can_pick_serials)
        with self.assertRaises(UserError):
            picking.action_rms_pick_serials()

    def test_06_cliente_sin_series_avisa(self):
        loc, route, _created = self._setup_client()
        order = self._sell(route, self.serial, 1)
        with self.assertRaises(UserError):
            order.picking_ids.action_rms_pick_serials()

    def _picking_plain(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id,
            'order_line': [(0, 0, {'product_id': self.serial.id, 'product_uom_qty': 1})]})
        order.action_confirm()
        return order.picking_ids
