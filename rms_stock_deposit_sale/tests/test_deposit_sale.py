from datetime import timedelta

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged


class DepositSaleCommon(TransactionCase):
    """Circuito completo de un depósito de venta en una sociedad."""

    company = None
    company_name = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if cls.company_name:
            cls.company = cls.env['res.company'].search([('name', 'ilike', cls.company_name)], limit=1)
            if not cls.company:
                cls.skipTest(cls, 'La sociedad %s no existe en esta base' % cls.company_name)
        cls.company = cls.company or cls.env.company
        cls.user_admin = cls.env.ref('base.user_admin')
        cls.user_admin.company_ids |= cls.company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.warehouse = cls.env['stock.warehouse']._rms_deposit_warehouse(cls.company)
        cls.stock = cls.warehouse.lot_stock_id
        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente depósito test', 'is_company': True, 'user_id': cls.env.ref('base.user_admin').id})
        cls.serial = cls.env['product.product'].create({
            'name': 'Monitor serie test', 'type': 'consu', 'is_storable': True, 'tracking': 'serial',
            'list_price': 100.0, 'invoice_policy': 'order'})
        cls.plain = cls.env['product.product'].create({
            'name': 'Cable test', 'type': 'consu', 'is_storable': True, 'tracking': 'none',
            'list_price': 10.0, 'invoice_policy': 'order'})
        cls.lots = cls.env['stock.lot']
        for name in ('T-1', 'T-2', 'T-3'):
            lot = cls.env['stock.lot'].create({'name': name, 'product_id': cls.serial.id,
                                               'company_id': cls.company.id})
            cls.env['stock.quant']._update_available_quantity(cls.serial, cls.stock, 1, lot_id=lot)
            cls.lots |= lot
        cls.env['stock.quant']._update_available_quantity(cls.plain, cls.stock, 10)

    # ---- utilidades
    def _setup_client(self):
        return self.env['res.partner']._rms_deposit_setup_partner(self.partner, self.company, self.warehouse)

    def _validate(self, picking, lots=None):
        """Valida un albarán con la cantidad hecha (y series) sin pasar por el checklist."""
        picking.action_assign()
        for move in picking.move_ids:
            if move.product_id.tracking == 'serial':
                move.move_line_ids.unlink()
                chosen = (lots or self.lots)[:int(move.product_uom_qty)]
                move.move_line_ids = [Command.create({
                    'product_id': move.product_id.id, 'lot_id': lot.id, 'quantity': 1,
                    'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id,
                    'picking_id': picking.id}) for lot in chosen]
            else:
                move.quantity = move.product_uom_qty
        picking.with_context(skip_sms=True, skip_backorder=True).button_validate()
        self.assertEqual(picking.state, 'done')

    def _send_to_client(self, loc, qty_serial=3, qty_plain=4, lots=None):
        cession = self.env['stock.cession'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id,
            'location_src_id': self.stock.id, 'location_dest_id': loc.id,
            'rms_line_ids': [Command.create({'product_id': self.serial.id, 'quantity': qty_serial}),
                             Command.create({'product_id': self.plain.id, 'quantity': qty_plain})]})
        cession.action_rms_prepare_out()
        self._validate(cession.picking_id, lots=lots)
        return cession

    def _sell(self, route, product, qty, lots=None):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': qty,
                                           'route_ids': [Command.set(route.ids)]})]})
        order.action_confirm()
        return order


@tagged('post_install', '-at_install')
class TestDepositSale(DepositSaleCommon):

    def test_01_alta_idempotente_y_tipos(self):
        loc, route, created = self._setup_client()
        self.assertTrue(created)
        self.assertEqual(loc.usage, 'transit')
        self.assertEqual(loc.company_id, self.company)
        self.assertTrue(loc.location_id.rms_customer_deposit)
        self.assertTrue(route.rms_deposit)
        self.assertTrue(route.sale_selectable)
        self.assertEqual(len(route.rule_ids), 1)
        self.assertEqual(route.rule_ids.location_src_id, loc)
        self.assertEqual(route.rule_ids.picking_type_id.rms_deposit_kind, 'sale')
        loc2, route2, created2 = self._setup_client()
        self.assertFalse(created2)
        self.assertEqual((loc, route), (loc2, route2))
        prefixes = {k: self.warehouse._rms_deposit_type(k).sequence_code for k in ('out', 'return', 'sale')}
        self.assertEqual(prefixes, {'out': 'DEP/ENV', 'return': 'DEP/VUE', 'sale': 'DEP/VTA'})
        for kind in ('out', 'return', 'sale'):
            self.assertEqual(self.warehouse._rms_deposit_type(kind).company_id, self.company)

    def test_02_alta_por_asistente(self):
        wiz = self.env['rms.deposit.setup.wizard'].create({
            'partner_id': self.partner.id, 'company_id': self.company.id})
        self.assertEqual(wiz.warehouse_id, self.warehouse)
        wiz.action_setup()
        self.assertEqual(wiz.state, 'done')
        self.assertTrue(wiz.route_id.rms_deposit)

    def _open_lots(self, cession):
        open_qty = cession._rms_open_units()
        return cession.rms_unit_ids.filtered(lambda u: open_qty.get(u.id)).lot_id

    def test_03_envio_venta_factura_y_stock_real(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        self.assertEqual(cession.picking_id.picking_type_id.rms_deposit_kind, 'out')
        self.assertIn('DEP/ENV', cession.picking_id.name)
        self.assertEqual(cession.rms_deposit_state, 'out')
        self.assertEqual(cession.rms_out_count, 7)
        order = self._sell(route, self.serial, 1)
        # según entregado: nada que facturar hasta validar el albarán
        self.assertEqual(order.order_line.qty_to_invoice, 0)
        self.assertEqual(order.invoice_status, 'no')
        pick = order.picking_ids
        self.assertEqual(pick.picking_type_id.rms_deposit_kind, 'sale')
        self.assertIn('DEP/VTA', pick.name)
        self.assertEqual(pick.location_id, loc)
        self._validate(pick, lots=self.lots[1])
        self.assertEqual(order.order_line.qty_to_invoice, 1)
        self.assertEqual(order.invoice_status, 'to invoice')
        # la ficha NO se toca: lo que hay en casa del cliente sale del stock real
        self.assertEqual(set(cession.rms_unit_ids.mapped('state')), {'out'})
        self.assertEqual(self._open_lots(cession), self.lots - self.lots[1])
        self.assertEqual(cession.rms_out_count, 6)
        quants = self.env['stock.quant'].search(self.env.ref(
            'rms_stock_deposit_sale.action_quant_deposit')._get_eval_context() and [
            ('location_id', '=', loc.id), ('quantity', '>', 0)])
        self.assertEqual(sorted(quants.filtered('lot_id').mapped('lot_id.name')), ['T-1', 'T-3'])
        invoice = order._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.quantity, 1)
        self.assertEqual(order.order_line.qty_to_invoice, 0)

    def test_04_venta_parcial_de_cantidad(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc)
        order = self._sell(route, self.plain, 1)
        self._validate(order.picking_ids)
        self.assertEqual(cession.rms_out_count, 6)
        self.assertEqual(set(cession.rms_unit_ids.mapped('state')), {'out'})

    def test_05_devolucion_con_tipo_propio_y_ficha_cerrada_por_stock(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc, qty_serial=2, qty_plain=1)
        order = self._sell(route, self.serial, 1)
        self._validate(order.picking_ids, lots=self.lots[0])
        cession.action_rms_register_return()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self.assertEqual(back.picking_type_id.rms_deposit_kind, 'return')
        self.assertIn('DEP/VUE', back.name)
        self.assertEqual(back.location_dest_id, self.stock)
        # la vuelta solo propone lo que de verdad sigue en el cliente (la serie vendida no)
        self.assertEqual(sum(back.move_ids.filtered(lambda m: m.product_id == self.serial).mapped('product_uom_qty')), 1)
        self.assertEqual(self._scan_state(back), [self.lots[1].name])
        self._validate(back, lots=self.lots[1])
        self.assertEqual(cession.rms_deposit_state, 'closed')

    def _scan_state(self, picking):
        """Series que el checklist de vuelta da por «en casa del cliente»."""
        return [row['serial'] for row in picking.rms_check_get_state()['outside'] if row['serial']]

    def test_06_regularizacion_por_inventario(self):
        loc, _route, _created = self._setup_client()
        cession = self._send_to_client(loc, qty_serial=2, qty_plain=1)
        quant = self.env['stock.quant'].search([('location_id', '=', loc.id), ('lot_id', '=', self.lots[0].id)])
        quant.inventory_quantity = 0
        quant.action_apply_inventory()
        self.assertEqual(self._open_lots(cession), self.lots[1])
        self.assertEqual(cession.rms_out_count, 2)

    def test_08_aviso_30_dias_solo_de_lo_que_sigue_fuera(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc, qty_serial=1, qty_plain=1)
        cession.rms_unit_ids.write({'date_out': fields.Datetime.now() - timedelta(days=40)})
        order = self._sell(route, self.serial, 1)
        self._validate(order.picking_ids, lots=self.lots[0])
        order2 = self._sell(route, self.plain, 1)
        self._validate(order2.picking_ids)
        activity = self.env.ref('rms_stock_delivery_check.mail_activity_type_deposit_long')
        self.env['stock.cession']._cron_rms_deposit_alerts()
        self.assertFalse(self.env['mail.activity'].search([
            ('res_model', '=', 'stock.cession'), ('res_id', '=', cession.id), ('activity_type_id', '=', activity.id)]))
        cession.invalidate_recordset()
        self.assertEqual(cession.rms_days_out, 0)
        # otro depósito con una serie que sigue fuera sí avisa
        cession2 = self._send_to_client(loc, qty_serial=1, qty_plain=1, lots=self.lots[1])
        cession2.rms_unit_ids.write({'date_out': fields.Datetime.now() - timedelta(days=40)})
        cession2.invalidate_recordset()
        self.assertTrue(cession2.rms_days_out >= 40)
        self.env['stock.cession']._cron_rms_deposit_alerts()
        self.assertTrue(self.env['mail.activity'].search([
            ('res_model', '=', 'stock.cession'), ('res_id', '=', cession2.id), ('activity_type_id', '=', activity.id)]))

    def test_09_hojas_imprimen(self):
        loc, route, _created = self._setup_client()
        cession = self._send_to_client(loc, qty_serial=2, qty_plain=1)
        report = self.env['ir.actions.report']
        html = report._render_qweb_html('rms_stock_delivery_check.report_deposit_delivery', cession.ids)[0]
        text = html.decode()
        self.assertIn('T-1', text)
        self.assertIn(self.partner.name, text)
        cession.action_rms_register_return()
        back = cession.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'return')
        self._validate(back, lots=self.lots[0])
        html = report._render_qweb_html('rms_stock_delivery_check.report_deposit_return', cession.ids)[0].decode()
        self.assertIn('T-1', html)

    def test_10_dias_fuera_desde_el_movimiento_al_cliente(self):
        loc, _route, _created = self._setup_client()
        cession = self._send_to_client(loc, qty_serial=1, qty_plain=1)
        cession.picking_id.move_line_ids.write({'date': fields.Datetime.now() - timedelta(days=40)})
        quants = self.env['stock.quant'].search([('location_id', '=', loc.id), ('quantity', '>', 0)])
        self.assertEqual(len(quants), 2)
        quants.invalidate_recordset()
        self.assertTrue(all(q.rms_days_out >= 40 for q in quants))

    def test_07_dos_clientes_no_se_mezclan(self):
        loc, route, _created = self._setup_client()
        other = self.env['res.partner'].create({'name': 'Otro cliente depósito', 'is_company': True})
        loc2, route2, _c = self.env['res.partner']._rms_deposit_setup_partner(other, self.company, self.warehouse)
        self.assertNotEqual(loc, loc2)
        self.assertNotEqual(route, route2)
        self.assertEqual(route2.rule_ids.location_src_id, loc2)


@tagged('post_install', '-at_install')
class TestDepositSaleET(TestDepositSale):
    """El mismo circuito completo en Espacio Tecnológico Audiovisual."""
    company_name = 'Espacio Tecnológico'
    allow_inherited_tests_method = True


@tagged('post_install', '-at_install')
class TestDepositSaleRJB(TestDepositSale):
    """El mismo circuito completo en RJB Proaudio."""
    company_name = 'RJB'
    allow_inherited_tests_method = True


@tagged('post_install', '-at_install')
class TestDepositSaleOtherCompanies(TransactionCase):
    """Lo mismo en cada sociedad del grupo con almacén (RMS PROAUDIO, ET, RJB): ubicación, ruta y tipos propios."""

    def test_multicompany_independent(self):
        companies = self.env['res.company'].search([]).filtered(
            lambda c: self.env['stock.warehouse'].search_count([('company_id', '=', c.id)]))
        partner = self.env['res.partner'].create({'name': 'Cliente multi', 'is_company': True})
        seen = set()
        for company in companies:
            wh = self.env['stock.warehouse']._rms_deposit_warehouse(company)
            loc, route, created = self.env['res.partner']._rms_deposit_setup_partner(partner, company, wh)
            self.assertTrue(created)
            self.assertEqual(loc.company_id, company)
            self.assertEqual(route.company_id, company)
            self.assertEqual(loc.location_id.company_id, company)
            for kind in ('out', 'return', 'sale'):
                self.assertEqual(wh._rms_deposit_type(kind).company_id, company)
            self.assertFalse({loc.id, route.id} & seen)
            seen |= {loc.id, route.id}
        self.assertGreaterEqual(len(companies), 1)
