from odoo import _, api, fields, models

# kind -> (nombre, code, prefijo): tipos de operación estándar de Odoo, solo con otro nombre/prefijo
TYPE_DEFS = {
    'out': ('Envío a depósito', 'outgoing', 'DEP/ENV'),
    'return': ('Vuelta de depósito', 'incoming', 'DEP/VUE'),
    'sale': ('Venta desde depósito', 'outgoing', 'DEP/VTA'),
}


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    rms_deposit_kind = fields.Selection(
        [(kind, vals[0]) for kind, vals in TYPE_DEFS.items()], string='Tipo de depósito', copy=False, index=True,
        help="Marca los tipos de operación del depósito de venta (DEP/ENV, DEP/VUE, DEP/VTA).")


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    def _rms_deposit_type(self, kind):
        """Tipo de operación de depósito de este almacén (se crea la primera vez; idempotente)."""
        self.ensure_one()
        name, code, prefix = TYPE_DEFS[kind]
        Type = self.env['stock.picking.type'].sudo().with_context(active_test=False)
        ptype = Type.search([('warehouse_id', '=', self.id), ('rms_deposit_kind', '=', kind)], limit=1)
        if ptype:
            return ptype
        root = self.env['stock.cession']._rms_deposit_location(self.company_id)
        customers = self.env.ref('stock.stock_location_customers')
        src, dest = {'out': (self.lot_stock_id, root), 'return': (root, self.lot_stock_id),
                     'sale': (root, customers)}[kind]
        return Type.create({
            'name': name, 'rms_deposit_kind': kind, 'code': code, 'sequence_code': prefix,
            'warehouse_id': self.id, 'company_id': self.company_id.id, 'default_location_src_id': src.id,
            'default_location_dest_id': dest.id, 'use_create_lots': False, 'use_existing_lots': True})

    @api.model
    def _rms_deposit_warehouse(self, company):
        """Almacén de la sociedad donde se montan los tipos DEP/* (el principal)."""
        return self.sudo().search([('company_id', '=', company.id)], order='sequence, id', limit=1)


class StockRoute(models.Model):
    _inherit = 'stock.route'

    rms_deposit_partner_id = fields.Many2one(
        'res.partner', string='Cliente del depósito', copy=False,
        help="Ruta creada por «Alta de depósito»: la línea del pedido que la use se factura según lo "
             "entregado (albarán «Venta desde depósito» validado).")


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def action_rms_deposit_setup(self):
        self.ensure_one()
        loc, route, created = self._rms_deposit_setup_partner(self.commercial_partner_id, self.env.company)
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': _("Depósito de %s", self.commercial_partner_id.name), 'type': 'success', 'sticky': False,
            'message': _("Ubicación %(loc)s y ruta «%(route)s» %(msg)s. Elige la ruta en la línea del pedido.",
                         loc=loc.complete_name, route=route.name,
                         msg=_("creadas") if created else _("ya existían"))}}

    @api.model
    def _rms_deposit_setup_partner(self, partner, company):
        """Alta de un cliente como depósito en `company`: ubicación hija de «Depósitos en clientes», ruta
        seleccionable en el pedido y su regla pull con el tipo DEP/VTA. Idempotente: (ubicación, ruta, creado)."""
        Location, Route = (self.env[m].sudo().with_company(company) for m in ('stock.location', 'stock.route'))
        partner = partner.commercial_partner_id
        warehouse = self.env['stock.warehouse']._rms_deposit_warehouse(company)
        sale_type = warehouse._rms_deposit_type('sale')
        for kind in ('out', 'return'):
            warehouse._rms_deposit_type(kind)
        root = self.env['stock.cession']._rms_deposit_location(company)
        route = Route.search([('rms_deposit_partner_id', '=', partner.id), ('company_id', '=', company.id)], limit=1)
        loc = route.rule_ids.location_src_id or Location.search([
            ('location_id', '=', root.id), ('name', '=', partner.name), ('company_id', '=', company.id)], limit=1)
        created = not (loc and route and route.rule_ids)
        loc = loc or Location.create({'name': partner.name, 'location_id': root.id, 'usage': 'transit',
                                      'company_id': company.id})
        route = route or Route.create({
            'name': _("Depósito %s", partner.name), 'sale_selectable': True, 'product_selectable': False,
            'company_id': company.id, 'rms_deposit_partner_id': partner.id})
        if not route.rule_ids:
            self.env['stock.rule'].sudo().with_company(company).create({
                'name': _("Venta desde %s", loc.complete_name), 'route_id': route.id, 'action': 'pull',
                'picking_type_id': sale_type.id, 'location_src_id': loc.id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
                'procure_method': 'make_to_stock', 'company_id': company.id, 'warehouse_id': warehouse.id})
        return loc, route, created


class StockLocation(models.Model):
    _inherit = 'stock.location'

    def _rms_in_customer_deposit(self):
        """¿Cuelga de «Depósitos en clientes» (o es ella)?"""
        self.ensure_one()
        return any(loc.rms_customer_deposit for loc in self.browse(
            [int(i) for i in self.parent_path.split('/') if i]))


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        touched = moves.filtered(lambda m: m.state == 'done' and (
            m.location_id._rms_in_customer_deposit() or m.location_dest_id._rms_in_customer_deposit()))
        if touched:  # venta, regularización, vuelta...: lo que hay en casa del cliente cambia
            self.env['stock.cession']._rms_refresh(touched.company_id.ids)
        return moves


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    rms_date_in = fields.Datetime(string='Desde', compute='_compute_rms_days_out')
    rms_days_out = fields.Integer(string='Días fuera', compute='_compute_rms_days_out')

    def _compute_rms_days_out(self):
        """Desde cuándo está ahí: último movimiento hecho que dejó ese producto/serie en esa ubicación
        (el `in_date` del quant es el de la primera entrada del lote en la empresa, no sirve)."""
        now = fields.Datetime.now()
        for quant in self:
            line = self.env['stock.move.line'].sudo().search([
                ('state', '=', 'done'), ('location_dest_id', '=', quant.location_id.id),
                ('product_id', '=', quant.product_id.id), ('lot_id', '=', quant.lot_id.id or False)],
                order='date desc, id desc', limit=1)
            quant.rms_date_in = line.date or quant.in_date
            quant.rms_days_out = max((now - quant.rms_date_in).days, 0) if quant.rms_date_in else 0


class StockMoveReservationStates(models.Model):
    _inherit = 'stock.move'

    def _rms_reservation_state_codes(self):
        # Los movimientos de depósito eligen las series a mano: sin restricción de estado.
        self.ensure_one()
        if self.picking_type_id.rms_deposit_kind:
            return False
        return super()._rms_reservation_state_codes()
