from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_deposit_sale import DepositSaleCommon


@tagged('post_install', '-at_install')
class TestDepositUx(DepositSaleCommon):
    """Depósitos con menos pasos: enviar, vender y devolver desde el pedido, sin administrador en el parcial."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in ('T-4', 'T-5'):
            lot = cls.env['stock.lot'].create({'name': name, 'product_id': cls.serial.id,
                                               'company_id': cls.company.id})
            cls.env['stock.quant']._update_available_quantity(cls.serial, cls.stock, 1, lot_id=lot)
            cls.lots |= lot
        cls.loc, cls.route, _created = cls._setup_client(cls)

    def _order(self, qty=2):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.serial.id, 'product_uom_qty': qty})]})
        order.action_confirm()
        return order

    def _dep(self, order):
        return order.picking_ids.filtered(
            lambda p: p.picking_type_id.rms_deposit_kind == 'sale' and p.state not in ('done', 'cancel'))

    def _normal(self, order):
        return order.picking_ids.filtered(
            lambda p: not p.picking_type_id.rms_deposit_kind and p.picking_type_id.code == 'outgoing'
            and p.state not in ('done', 'cancel'))

    def _send(self, order, names=None):
        """Diálogo «Enviar a depósito»: lo marcado de entrada, o solo las series indicadas."""
        action = order.action_rms_send_to_deposit()
        wizard = self.env['rms.order.deposit.wizard'].browse(action['res_id'])
        if names:
            for line in wizard.line_ids:
                line.selected = line.lot_id.name in names
        return wizard.action_confirm()

    def _sent_order(self, qty=2):
        order = self._order(qty)
        result = self._send(order)
        self.assertEqual(result['tag'], 'display_notification')
        return order, order.rms_cession_ids

    def _resolve(self, order, mode, keep=None):
        action = order.action_rms_deposit_buy() if mode == 'buy' else order.action_rms_deposit_return()
        wizard = self.env['rms.order.deposit.resolve'].browse(action['res_id'])
        if keep is not None:
            for line in wizard.line_ids:
                line.selected = line.lot_id.name in keep
        return wizard, wizard.action_confirm()

    # ---------------------------------------------------------------- enviar
    def test_01_envio_todo_en_verde_valida_sin_checklist(self):
        order = self._order(2)
        action = order.action_rms_send_to_deposit()
        wizard = self.env['rms.order.deposit.wizard'].browse(action['res_id'])
        self.assertEqual(wizard.selected_count, 2)  # marcadas de entrada: lo pendiente
        result = wizard.action_confirm()
        self.assertEqual(result['tag'], 'display_notification')
        cession = order.rms_cession_ids
        self.assertEqual(cession.rms_deposit_state, 'out')
        self.assertEqual(cession.picking_id.state, 'done')
        self.assertEqual(cession.picking_id.rms_check_state, 'done')
        # los documentos se crean igual: las 2 series quedan leídas en la entrega desde depósito
        dep = self._dep(order)
        self.assertIn('DEP/VTA', dep.name)
        self.assertEqual(len(dep.rms_check_scan_ids.filtered(lambda s: s.result == 'ok')), 2)
        self.assertEqual(order.rms_deposit_units, 2)
        self.assertTrue(order.rms_deposit_since)

    def test_02_envio_con_revision_pendiente_abre_el_checklist(self):
        lot = self.lots[0]
        lot.product_state_id = self.env.ref('rms_product_state.state_ex_demo')
        order = self._order(1)
        wizard = self.env['rms.order.deposit.wizard'].browse(order.action_rms_send_to_deposit()['res_id'])
        for line in wizard.line_ids:
            line.selected = line.lot_id == lot
        result = wizard.action_confirm()
        self.assertEqual(result['tag'], 'rms_stock_delivery_check.checklist')  # no se valida en silencio
        picking = self.env['stock.picking'].browse(result['params']['picking_id'])
        self.assertNotEqual(picking.state, 'done')
        self.assertEqual(picking.rms_check_state, 'in_progress')

    def test_03_finish_and_validate_no_valida_con_pendientes(self):
        lot = self.lots[0]
        lot.product_state_id = self.env.ref('rms_product_state.state_ex_demo')
        order = self._order(1)
        wizard = self.env['rms.order.deposit.wizard'].browse(order.action_rms_send_to_deposit()['res_id'])
        for line in wizard.line_ids:
            line.selected = line.lot_id == lot
        picking = self.env['stock.picking'].browse(wizard.action_confirm()['params']['picking_id'])
        with self.assertRaisesRegex(UserError, 'Revisado'):
            picking.rms_check_finish_and_validate()
        self.assertNotEqual(picking.state, 'done')
        scan = picking.rms_check_scan_ids.filtered('needs_review')
        picking.rms_check_set_reviewed(scan.id, True)
        self.assertEqual(picking.rms_check_finish_and_validate()['status'], 'done')

    def test_04_un_paso_solo_en_depositos(self):
        order, cession = self._sent_order(1)
        self.assertTrue(cession.picking_id.rms_check_get_state()['picking']['one_step'])
        self.assertTrue(self._dep(order).rms_check_get_state()['picking']['one_step'])
        order2 = self._order(1)
        self.assertFalse(self._normal(order2).rms_check_get_state()['picking']['one_step'])  # OUT normal: sin cambio

    # ---------------------------------------------------------------- vender
    def test_05_compra_total_desde_el_pedido(self):
        order, cession = self._sent_order(2)
        wizard, result = self._resolve(order, 'buy')
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(order.order_line.qty_delivered, 2)
        self.assertEqual(cession.rms_sold_count, 2)
        self.assertEqual(cession.rms_deposit_state, 'closed')
        self.assertEqual(order.invoice_status, 'to invoice')
        self.assertFalse(order.rms_deposit_units)

    def test_06_compra_parcial_sin_administrador(self):
        order, cession = self._sent_order(2)
        wizard, result = self._resolve(order, 'buy', keep=('T-1',))
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(order.order_line.qty_delivered, 1)
        self.assertEqual(cession.rms_sold_count, 1)
        self.assertEqual(cession.rms_deposit_state, 'out')
        pending = self._dep(order)  # lo que no compró sigue pendiente, sin pasar por el administrador
        self.assertEqual(sum(pending.move_ids.mapped('product_uom_qty')), 1)
        done = order.picking_ids.filtered(lambda p: p.picking_type_id.rms_deposit_kind == 'sale' and p.state == 'done')
        self.assertEqual(done.rms_check_state, 'done')
        self.assertFalse(done.rms_check_finished_by_id.id != self.env.uid)

    def test_07_compra_sin_marcar_nada_avisa(self):
        order, cession = self._sent_order(2)
        action = order.action_rms_deposit_buy()
        wizard = self.env['rms.order.deposit.resolve'].browse(action['res_id'])
        wizard.line_ids.selected = False
        with self.assertRaises(UserError):
            wizard.action_confirm()

    # ---------------------------------------------------------------- devolver
    def test_08_vuelta_desde_el_pedido_y_la_entrega_vuelve_al_almacen(self):
        order, cession = self._sent_order(2)
        self.assertFalse(self._normal(order))
        wizard, result = self._resolve(order, 'return')
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(cession.rms_deposit_state, 'returned')
        normal = self._normal(order)
        self.assertEqual(sum(normal.move_ids.mapped('product_uom_qty')), 2)
        self.assertEqual(normal.location_id, self.stock)
        self.assertFalse(self._dep(order))

    def test_09_cuadre_enviadas_igual_vendidas_mas_devueltas(self):
        order, cession = self._sent_order(2)
        self._resolve(order, 'buy', keep=('T-1',))
        self._resolve(order, 'return')
        self.assertEqual(cession.rms_deposit_state, 'closed')
        returned = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return' and p.state == 'done')
        sent = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'out' and p.state == 'done')
        self.assertEqual(len(sent.move_line_ids), 2)
        self.assertEqual(len(returned.move_line_ids), 1)
        self.assertEqual(cession.rms_sold_count, 1)
        self.assertEqual(cession.rms_out_count, 0)
        self.assertEqual(order.order_line.qty_delivered, 1)

    def test_10_dep_vta_incompleta_ya_no_pasa_al_administrador(self):
        order, cession = self._sent_order(2)
        dep = self._dep(order)
        scan = dep.rms_check_scan_ids.filtered(lambda s: s.lot_id.name == 'T-2')
        dep.rms_check_undo(scan.id)
        self.assertEqual(dep.rms_check_finish()['status'], 'ready')
        dep.rms_check_validate()
        self.assertEqual(dep.state, 'done')
        self.assertEqual(order.order_line.qty_delivered, 1)

    def test_11_la_compra_solo_ofrece_las_series_de_ese_pedido(self):
        order, cession = self._sent_order(2)
        other = self._order(1)
        self._send(other)  # otro pedido del mismo cliente: su serie también está en su ubicación
        wizard = self.env['rms.order.deposit.resolve'].browse(order.action_rms_deposit_buy()['res_id'])
        self.assertEqual(wizard.line_ids.lot_id, order.rms_cession_ids._rms_open_rows() and
                         self.env['stock.lot'].concat(*[r['lot'] for r in cession._rms_open_rows()]))
        self.assertEqual(len(wizard.line_ids), 2)

    def test_05_vender_deposito_con_demo_se_bloquea(self):
        """Un Demo puede ir al depósito, pero vender el depósito exige pasarlo antes a Ex-Demo."""
        order, cession = self._sent_order(1)
        lot = cession.rms_quant_ids.lot_id
        lot.product_state_id = self.env.ref('rms_product_state.state_demo')
        with self.assertRaisesRegex(Exception, 'con nº de serie %s debe pasarse a Ex-Demo y tener precio' % lot.name):
            self._resolve(order, 'buy')
            self.env['rms.order.deposit.resolve'].search([], order='id desc', limit=1).action_confirm()

    def test_05b_vender_deposito_con_ex_demo_sin_precio_se_bloquea(self):
        """Pasar el Demo a Ex-Demo no basta: sin precio de lote tampoco se vende el depósito."""
        order, cession = self._sent_order(1)
        lot = cession.rms_quant_ids.lot_id
        lot.product_state_id = self.env.ref('rms_product_state.state_ex_demo')
        self.assertFalse(lot.custom_price)
        with self.assertRaisesRegex(Exception, 'con nº de serie %s es Ex-Demo y debe tener precio' % lot.name):
            self._resolve(order, 'buy')
            self.env['rms.order.deposit.resolve'].search([], order='id desc', limit=1).action_confirm()

    def test_05c_vender_deposito_con_ex_demo_con_precio_pasa(self):
        order, cession = self._sent_order(1)
        lot = cession.rms_quant_ids.lot_id
        lot.write({'product_state_id': self.env.ref('rms_product_state.state_ex_demo').id, 'custom_price': 50.0})
        self._resolve(order, 'buy')
        self.assertEqual(order.order_line.qty_delivered, 1)
