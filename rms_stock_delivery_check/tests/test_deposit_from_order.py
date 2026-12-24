from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .test_deposit_sale import DepositSaleCommon


@tagged('post_install', '-at_install')
class TestDepositFromOrder(DepositSaleCommon):
    """Enviar a depósito desde el pedido de venta: envío → venta, envío → vuelta y parcial."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in ('T-4', 'T-5'):
            lot = cls.env['stock.lot'].create({'name': name, 'product_id': cls.serial.id,
                                               'company_id': cls.company.id})
            cls.env['stock.quant']._update_available_quantity(cls.serial, cls.stock, 1, lot_id=lot)
            cls.lots |= lot
        cls.loc, cls.route, _created = cls._setup_client(cls)

    # ---- utilidades
    def _order(self, qty=3):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': self.serial.id, 'product_uom_qty': qty})]})
        order.action_confirm()
        return order

    def _finish(self, picking, partial=None):
        status = picking.rms_check_finish()['status']
        if partial and picking.picking_type_id.rms_deposit_kind == 'sale':
            self.assertEqual(status, 'ready')  # lo que no se compra sigue en depósito: sin administrador
        elif partial:
            self.assertEqual(status, 'pending_admin')
            picking.rms_check_decide_partial(partial)
        else:
            self.assertEqual(status, 'ready')
        picking.rms_check_validate()
        self.assertEqual(picking.state, 'done')

    def _send(self, order, names):
        lots = self.lots.filtered(lambda l: l.name in names)
        action = order.action_rms_send_to_deposit()
        rows = self.env['rms.order.deposit.wizard'].browse(action['res_id']).line_ids.filtered(
            lambda r: r.lot_id in lots)
        self.assertEqual(len(rows), len(lots))
        result = rows.action_send_to_deposit()
        self.assertEqual(result['tag'], 'rms_stock_delivery_check.checklist')
        env_picking = self.env['stock.picking'].browse(result['params']['picking_id'])
        return env_picking, env_picking.rms_cession_id

    def _dep(self, order):
        return order.picking_ids.filtered(
            lambda p: p.picking_type_id.rms_deposit_kind == 'sale' and p.state not in ('done', 'cancel'))

    def _normal(self, order):
        return order.picking_ids.filtered(
            lambda p: not p.picking_type_id.rms_deposit_kind and p.picking_type_id.code == 'outgoing'
            and p.state not in ('done', 'cancel'))

    # ---- tests
    def test_01_envio_crea_deposito_vinculado_sin_tocar_el_pedido(self):
        order = self._order(3)
        normal = self._normal(order)
        env_picking, cession = self._send(order, ('T-1', 'T-2'))
        self.assertEqual(cession.rms_sale_order_id, order)
        self.assertEqual(cession.rms_deposit_kind, 'sale')
        self.assertEqual(order.rms_cession_count, 1)
        self.assertIn('DEP/ENV', env_picking.name)
        self.assertEqual(env_picking.rms_check_scan_ids.lot_id, self.lots[:2])
        # hasta validar la salida, la entrega sigue siendo la normal
        self.assertEqual(self._normal(order), normal)
        self.assertFalse(self._dep(order))
        self.assertFalse(order.order_line.route_ids)

    def test_02_validar_envio_reencamina_entrega_y_venta(self):
        order = self._order(3)
        env_picking, cession = self._send(order, ('T-1', 'T-2'))
        self._finish(env_picking)
        self.assertEqual(cession.rms_deposit_state, 'out')
        self.assertEqual(self.env['stock.lot'].concat(*[r['lot'] for r in cession._rms_open_rows()]), self.lots[:2])
        # 2 uds salen de casa del cliente (DEP/VTA, con las series leídas) y 1 del almacén
        dep, normal = self._dep(order), self._normal(order)
        self.assertEqual(dep.location_id, self.loc)
        self.assertIn('DEP/VTA', dep.name)
        self.assertEqual(sum(dep.move_ids.mapped('product_uom_qty')), 2)
        self.assertEqual(dep.rms_check_scan_ids.filtered(lambda s: s.result == 'ok').lot_id, self.lots[:2])
        self.assertEqual(sum(normal.move_ids.mapped('product_uom_qty')), 1)
        self.assertEqual(normal.location_id, self.stock)
        self.assertIn(self.route, order.order_line.route_ids)
        self.assertEqual(order.order_line.qty_to_invoice, 0)
        # el cliente compra: se valida la entrega del propio pedido, sin descontar dos veces
        self._finish(dep)
        self.assertEqual(order.order_line.qty_delivered, 2)
        self.assertEqual(order.order_line.qty_to_invoice, 2)
        self.assertEqual(order.invoice_status, 'to invoice')
        self.assertFalse(order.invoice_ids)  # no factura sola
        self.assertEqual(cession.rms_deposit_state, 'closed')
        self.assertEqual(cession.rms_sold_count, 2)
        quants = self.env['stock.quant'].search([
            ('lot_id', 'in', self.lots[:2].ids), ('quantity', '>', 0), ('location_id.usage', 'in', ('internal', 'transit'))])
        self.assertFalse(quants)
        self.assertEqual(sum(self.env['stock.quant'].search([
            ('product_id', '=', self.serial.id), ('location_id', '=', self.stock.id)]).mapped('quantity')), 3)

    def test_03_envio_y_devolucion_la_entrega_vuelve_al_almacen_y_es_un_bucle(self):
        order = self._order(2)
        env_picking, cession = self._send(order, ('T-1', 'T-2'))
        self._finish(env_picking)
        self.assertFalse(self._normal(order))  # toda la entrega pasó a depósito
        self.assertEqual(self._dep(order).location_id, self.loc)
        # vuelve todo
        cession.action_rms_pick_return_serials()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.env['rms.deposit.serial.wizard'].browse(cession.action_rms_pick_return_serials()['res_id']).action_confirm()
        self._finish(back)
        self.assertEqual(cession.rms_deposit_state, 'returned')
        normal = self._normal(order)
        self.assertEqual(len(normal), 1)
        self.assertEqual(normal.location_id, self.stock)
        self.assertEqual(sum(normal.move_ids.mapped('product_uom_qty')), 2)
        self.assertFalse(self._dep(order))
        self.assertFalse(order.order_line.route_ids)
        self.assertFalse(normal.rms_check_scan_ids.filtered(lambda s: not s.undone))
        # la entrega que se quedó vacía no queda en borrador ni con lecturas colgando
        self.assertFalse(self.env['stock.picking'].search([
            ('picking_type_id.rms_deposit_kind', '=', 'sale'), ('partner_id', '=', self.partner.id),
            ('state', '=', 'draft')]))
        self.assertFalse(self.env['rms.delivery.scan'].search([
            ('lot_id', 'in', self.lots[:2].ids), ('undone', '=', False), ('picking_id.state', 'not in', ('done', 'cancel'))]))
        # bucle: se vuelve a mandar una unidad a depósito (otro depósito del mismo pedido)
        env2, cession2 = self._send(order, ('T-3',))
        self._finish(env2)
        self.assertEqual(order.rms_cession_count, 2)
        self.assertEqual(sum(self._dep(order).move_ids.mapped('product_uom_qty')), 1)
        self.assertEqual(sum(self._normal(order).move_ids.mapped('product_uom_qty')), 1)

    def test_04_parcial_vende_una_y_devuelve_otra(self):
        order = self._order(2)
        env_picking, cession = self._send(order, ('T-1', 'T-2'))
        self._finish(env_picking)
        dep = self._dep(order)
        # solo se vende T-1: se quita T-2 de la lectura y la entrega sale parcial
        scan = dep.rms_check_scan_ids.filtered(lambda s: s.lot_id.name == 'T-2')
        dep.rms_check_undo(scan.id)
        self._finish(dep, partial='backorder')
        self.assertEqual(order.order_line.qty_delivered, 1)
        self.assertEqual(cession.rms_sold_count, 1)
        self.assertEqual(cession.rms_deposit_state, 'out')
        pending = self._dep(order)
        self.assertEqual(sum(pending.move_ids.mapped('product_uom_qty')), 1)
        # T-2 vuelve al almacén: lo pendiente del pedido vuelve a ser entrega normal
        cession.action_rms_pick_return_serials()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.env['rms.deposit.serial.wizard'].browse(cession.action_rms_pick_return_serials()['res_id']).action_confirm()
        self._finish(back)
        self.assertEqual(cession.rms_deposit_state, 'closed')
        self.assertFalse(self._dep(order))
        normal = self._normal(order)
        self.assertEqual(sum(normal.move_ids.mapped('product_uom_qty')), 1)
        self.assertEqual(normal.location_id, self.stock)
        self.assertEqual(cession.rms_sold_count, 1)
        # cuadra: 2 enviadas = 1 vendida + 1 devuelta
        sent = sum(cession._rms_done_lines('out').mapped('quantity'))
        back_qty = sum(cession._rms_done_lines('return').mapped('quantity'))
        self.assertEqual(sent, cession.rms_sold_count + back_qty)

    def test_05_no_se_cancela_con_deposito_abierto(self):
        order = self._order(2)
        env_picking, cession = self._send(order, ('T-1',))
        with self.assertRaises(UserError):  # salida sin validar
            order._action_cancel()
        self._finish(env_picking)
        with self.assertRaises(UserError):  # material en casa del cliente
            order._action_cancel()
        cession.action_rms_pick_return_serials()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.env['rms.deposit.serial.wizard'].browse(cession.action_rms_pick_return_serials()['res_id']).action_confirm()
        self._finish(back)
        order._action_cancel()
        self.assertEqual(order.state, 'cancel')

    def test_06_solo_series_del_almacen_y_tope_del_pedido(self):
        order = self._order(1)
        with self.assertRaises(UserError):
            self._send(order, ('T-1', 'T-2'))  # el pedido solo pide 1
        action = order.action_rms_send_to_deposit()
        self.assertEqual(action['target'], 'new')  # diálogo, no listado a página entera
        wizard = self.env['rms.order.deposit.wizard'].browse(action['res_id'])
        rows = wizard.line_ids
        self.assertEqual(rows.lot_id, self.lots)
        self.assertEqual(set(rows.location_id.ids), {self.stock.id})
        self.assertEqual(wizard.selected_count, 1)  # marcados de entrada: solo lo que pide el pedido
        # confirmar el diálogo con lo marcado de entrada (todo en verde) crea el depósito y lo valida
        result = wizard.action_confirm()
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual(order.rms_cession_ids.rms_sale_order_id, order)
        self.assertEqual(order.rms_cession_ids.picking_id.state, 'done')

    def test_07_desde_la_entrega_pendiente(self):
        order = self._order(2)
        picking = self._normal(order)
        self.assertTrue(picking.rms_can_send_deposit)
        action = picking.action_rms_send_to_deposit()
        self.assertEqual(action['res_model'], 'rms.order.deposit.wizard')
        rows = self.env['rms.order.deposit.wizard'].browse(action['res_id']).line_ids
        rows.filtered(lambda r: r.lot_id == self.lots[0]).action_send_to_deposit()
        self.assertEqual(order.rms_cession_ids.rms_sale_order_id, order)

    def test_08_series_ya_leidas_en_la_entrega_normal_se_sueltan(self):
        order = self._order(2)
        normal = self._normal(order)
        normal.rms_check_scan('T-1')
        self.assertEqual(len(normal.rms_check_scan_ids), 1)
        env_picking, _cession = self._send(order, ('T-1',))
        self.assertTrue(normal.rms_check_scan_ids.filtered('undone'))
        self.assertEqual(env_picking.rms_check_scan_ids.filtered(lambda s: s.result == 'ok').lot_id, self.lots[0])

    def test_09_tras_la_vuelta_la_entrega_normal_se_valida_y_factura(self):
        order = self._order(2)
        env_picking, cession = self._send(order, ('T-1', 'T-2'))
        self._finish(env_picking)
        cession.action_rms_pick_return_serials()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.env['rms.deposit.serial.wizard'].browse(cession.action_rms_pick_return_serials()['res_id']).action_confirm()
        self._finish(back)
        normal = self._normal(order)
        self._validate(normal, lots=self.lots[:2])
        self.assertEqual(order.order_line.qty_delivered, 2)
        # una entrega normal no pasa por el depósito: la venta sale del almacén
        self.assertEqual(normal.location_id, self.stock)
        self.assertEqual(order.invoice_status, 'to invoice')
        self.assertEqual(cession.rms_deposit_state, 'returned')

    def test_10_comercial_sin_inventario_abre_el_pedido_con_deposito(self):
        """Los contadores de depósito no exigen acceso a stock.cession (comerciales sin Inventario)."""
        order = self._order(1)
        env_picking, cession = self._send(order, ('T-1',))
        self.assertTrue(cession)
        salesman = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Comercial sin inventario', 'login': 'comercial_sin_inv_dep',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'group_ids': [Command.set([self.env.ref('base.group_user').id,
                                       self.env.ref('sales_team.group_sale_salesman').id])]})
        self.assertFalse(salesman.has_group('stock.group_stock_user'))
        order.user_id = salesman  # regla «solo documentos propios»
        as_salesman = order.with_user(salesman)
        with self.assertRaises(AccessError):
            cession.with_user(salesman).read(['name'])
        self.assertEqual(as_salesman.rms_cession_count, 1)
        self.assertTrue(as_salesman.rms_deposit_open)
        as_salesman.invalidate_recordset()
        self.assertEqual(as_salesman.read(['rms_cession_count', 'rms_deposit_open'])[0]['rms_cession_count'], 1)

    def test_11_demo_se_envia_a_deposito_desde_el_pedido(self):
        """Un Demo se puede enviar a depósito desde el pedido; lo que se bloquea es vender el depósito."""
        demo = self.env.ref('rms_product_state.state_demo')
        self.lots[0].product_state_id = demo
        order = self._order(1)
        env_picking, cession = self._send(order, ('T-1',))
        self._finish(env_picking)  # DEP/ENV validado: la entrega pasa a DEP/VTA y reserva el Demo sin error
        dep = self._dep(order)
        self.assertTrue(dep)
        self.assertEqual(cession.rms_deposit_state, 'out')
        # vender el depósito con el Demo: aviso al marcar/validar la línea
        with self.assertRaisesRegex(ValidationError, 'Ex-Demo'), self.cr.savepoint():
            dep.move_ids.move_line_ids.unlink()
            self.env['stock.move.line'].create({
                'move_id': dep.move_ids.id, 'picking_id': dep.id, 'product_id': self.serial.id,
                'lot_id': self.lots[0].id, 'quantity': 1, 'picked': True,
                'location_id': dep.move_ids.location_id.id, 'location_dest_id': dep.move_ids.location_dest_id.id})
        with self.assertRaisesRegex(ValidationError, 'Ex-Demo'), self.cr.savepoint():
            dep.move_ids.move_line_ids.unlink()
            dep.move_ids.move_line_ids = [Command.create({
                'product_id': self.serial.id, 'lot_id': self.lots[0].id, 'quantity': 1,
                'location_id': dep.move_ids.location_id.id, 'location_dest_id': dep.move_ids.location_dest_id.id,
                'picking_id': dep.id})]
            dep.move_ids.move_line_ids._action_done()

    # ---- permisos
    def test_usuario_sin_inventario_abre_albaran_ajeno_y_serie(self):
        picking = self._normal(self._order())
        user = new_test_user(
            self.env, login='vendedor_sin_inventario', groups='base.group_user,sales_team.group_sale_salesman',
            company_id=self.company.id, company_ids=[Command.set(self.company.ids)])
        with self.assertRaises(AccessError):
            picking.sale_id.with_user(user).check_access('read')  # el pedido es de otro
        self.env.invalidate_all()
        picking.with_user(user).read(['rms_check_progress', 'rms_check_incident_count', 'rms_can_send_deposit'])
        arch = self.env['stock.lot'].with_user(user).get_view(view_type='form')['arch']
        self.assertNotIn('purchase_order_count', arch)
