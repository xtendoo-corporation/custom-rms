from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

from .tools import clean_code

OPEN_STATES = ('draft', 'preparing', 'out', 'partial')
PENDING_MOVE_STATES = ('draft', 'waiting', 'confirmed', 'partially_available', 'assigned')


class StockMove(models.Model):
    _inherit = 'stock.move'

    rms_orig_location_id = fields.Many2one(
        'stock.location', string='Origen antes del depósito', copy=False,
        help="De dónde salía esta línea antes de pasarla a depósito (para devolverla a su sitio si el material vuelve).")
    rms_orig_type_id = fields.Many2one(
        'stock.picking.type', string='Operación antes del depósito', copy=False)


class StockCession(models.Model):
    _inherit = 'stock.cession'

    rms_sale_order_id = fields.Many2one(
        'sale.order', string='Pedido de venta', copy=False, index=True, readonly=True, tracking=True,
        help="Pedido al que se envió este material «a ver si lo compra»: si el cliente compra, se valida la "
             "entrega del propio pedido (sale de la ubicación del cliente); si no, vuelve al almacén.")
    rms_sold_count = fields.Float(
        string='Vendido / regularizado', compute='_compute_rms_deposit', store=True,
        help="Lo que salió a casa del cliente, no ha vuelto y ya no está allí (se vendió o se regularizó).")

    def _rms_picking_done(self, picking):
        super()._rms_picking_done(picking)
        if self.rms_sale_order_id:
            self.rms_sale_order_id._rms_sync_deposit_routes()


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rms_cession_ids = fields.One2many('stock.cession', 'rms_sale_order_id', string='Depósitos')
    rms_cession_count = fields.Integer(string='Depósitos', compute='_compute_rms_cession_count')
    rms_deposit_open = fields.Boolean(string='Con depósito abierto', compute='_compute_rms_cession_count')

    @api.depends('rms_cession_ids', 'rms_cession_ids.rms_deposit_state')
    def _compute_rms_cession_count(self):
        # sudo acotado: los comerciales (sin Inventario) abren el presupuesto y solo ven el contador,
        # no leen stock.cession.
        for order in self:
            cessions = order.sudo().rms_cession_ids
            order.rms_cession_count = len(cessions)
            order.rms_deposit_open = any(c.rms_deposit_state in OPEN_STATES for c in cessions)

    def action_view_rms_cessions(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('rms_stock_delivery_check.action_deposit')
        action['domain'] = [('rms_sale_order_id', '=', self.id)]
        action['context'] = {}
        if len(self.rms_cession_ids) == 1:
            action.update({'view_mode': 'form', 'res_id': self.rms_cession_ids.id, 'views': [(False, 'form')]})
        return action

    def _action_cancel(self):
        for order in self:
            open_cession = order.sudo().rms_cession_ids.filtered(lambda c: c.rms_deposit_state in OPEN_STATES)
            if open_cession:
                raise UserError(_(
                    "El pedido %(order)s tiene un depósito abierto (%(deposit)s): registra la vuelta del "
                    "material (o ciérralo) antes de cancelar el pedido.",
                    order=order.name, deposit=', '.join(open_cession.mapped('name'))))
        return super()._action_cancel()

    # ------------------------------------------------------------ qué hay pendiente
    def _rms_normal_moves(self):
        """Líneas de entrega SERIE del pedido que aún salen del almacén normal (pendientes de validar)."""
        self.ensure_one()
        return self.picking_ids.move_ids.filtered(
            lambda m: m.state in PENDING_MOVE_STATES and m.product_id.tracking == 'serial'
            and m.picking_type_id.code == 'outgoing' and not m.picking_type_id.rms_deposit_kind
            and m.sale_line_id.order_id == self)

    def _rms_deposit_moves(self):
        """Líneas de entrega SERIE del pedido que ya salen de casa del cliente (pendientes de validar)."""
        self.ensure_one()
        return self.picking_ids.move_ids.filtered(
            lambda m: m.state in PENDING_MOVE_STATES and m.product_id.tracking == 'serial'
            and m.picking_type_id.rms_deposit_kind == 'sale' and m.sale_line_id.order_id == self)

    # ------------------------------------------------------------ asistente: elegir series
    def action_rms_send_to_deposit(self):
        """Abre el listado de nº de serie del almacén de RMS que se pueden mandar a casa del cliente."""
        self.ensure_one()
        if self.state != 'sale':
            raise UserError(_("Solo se puede enviar a depósito un pedido confirmado."))
        moves = self._rms_normal_moves()
        picking = self.env['stock.picking'].browse(self.env.context.get('rms_picking_id'))
        if picking:
            moves = moves.filtered(lambda m: m.picking_id == picking)
        if not moves:
            raise UserError(_("No hay nada pendiente de entregar con nº de serie que se pueda mandar a depósito."))
        demand = {}
        for move in moves:
            demand[move.product_id] = demand.get(move.product_id, 0.0) + move.product_uom_qty
        stock = self.warehouse_id.lot_stock_id
        busy = self.env['rms.delivery.scan'].sudo().search([
            ('undone', '=', False), ('result', 'in', ('ok', 'amber')), ('approval_state', '!=', 'rejected'),
            ('picking_id.state', 'not in', ('done', 'cancel')), ('picking_id.sale_id', '!=', self.id),
            ('lot_id', '!=', False)]).lot_id
        quants = self.env['stock.quant'].sudo().search([
            ('location_id', 'child_of', stock.id), ('quantity', '>', 0), ('lot_id', '!=', False),
            ('product_id', 'in', [p.id for p in demand]), ('lot_id', 'not in', busy.ids)],
            order='in_date, id')
        if not quants:
            raise UserError(_("No hay nº de serie disponibles en el almacén de los productos pendientes de este pedido."))
        # marcados de entrada: los más antiguos hasta lo pendiente de cada producto
        left = dict(demand)
        vals = []
        for q in quants:
            take = left.get(q.product_id, 0) >= 1
            if take:
                left[q.product_id] -= 1
            vals.append(Command.create({
                'product_id': q.product_id.id, 'lot_id': q.lot_id.id, 'location_id': q.location_id.id,
                'selected': take}))
        wizard = self.env['rms.order.deposit.wizard'].create({
            'order_id': self.id, 'picking_id': picking.id or False, 'line_ids': vals})
        return {
            'type': 'ir.actions.act_window', 'name': _("Enviar a depósito"),
            'res_model': 'rms.order.deposit.wizard', 'res_id': wizard.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
        }

    def _rms_send_lots_to_deposit(self, lots):
        """Crea el depósito (DEP/ENV) vinculado al pedido con esos nº de serie y devuelve el albarán de salida.
        Nada cambia en el pedido hasta que se valide la salida: entonces la entrega pasa a la ubicación del cliente."""
        self.ensure_one()
        if self.state != 'sale':
            raise UserError(_("Solo se puede enviar a depósito un pedido confirmado."))
        if not lots:
            raise UserError(_("Marca al menos un nº de serie."))
        moves = self._rms_normal_moves()
        per_product = {}
        for lot in lots:
            per_product[lot.product_id] = per_product.get(lot.product_id, 0) + 1
        for product, qty in per_product.items():
            pending = sum(moves.filtered(lambda m: m.product_id == product).mapped('product_uom_qty'))
            if qty > pending:
                raise UserError(_(
                    "Has marcado %(qty)s unidades de %(product)s y el pedido solo tiene %(pending)s pendientes "
                    "de entregar.", qty=qty, product=product.display_name, pending=pending))
        self._rms_release_lots(lots)
        company = self.company_id
        location, _route, _created = self.env['res.partner']._rms_deposit_setup_partner(
            self.partner_id.commercial_partner_id, company)
        stock = self.warehouse_id.lot_stock_id
        cession = self.env['stock.cession'].with_company(company).sudo().create({
            'partner_id': self.partner_id.id, 'company_id': company.id,
            'location_src_id': stock.id, 'location_dest_id': location.id,
            'rms_deposit_kind': 'sale', 'rms_sale_order_id': self.id,
            'rms_line_ids': [fields.Command.create({'product_id': product.id, 'quantity': qty})
                             for product, qty in per_product.items()],
        })
        cession.action_rms_prepare_out()
        picking = cession.picking_id.sudo()
        for lot in lots:
            picking.rms_check_scan(clean_code(lot.name) or lot.name)
        self.message_post(body=_(
            "Enviado a depósito (%(deposit)s, salida %(picking)s): %(lots)s. Al validar la salida, la entrega "
            "del pedido pasará a salir de la ubicación del cliente.",
            deposit=cession.name, picking=picking.name, lots=', '.join(lots.mapped('name'))))
        return picking

    def _rms_send_and_validate(self, lots):
        """Enviar a depósito sin pasar por el checklist cuando todas las series salen en verde (marcarlas en la
        oficina basta). Si alguna sale en ámbar o en rojo, abre el checklist con todo ya leído. Se valida con
        permisos de sistema como el resto del alta del depósito; las lecturas, el depósito y el albarán quedan
        a nombre del usuario."""
        self.ensure_one()
        picking = self._rms_send_lots_to_deposit(lots).sudo()
        scans = picking.rms_check_scan_ids.filtered(lambda s: not s.undone)
        clean = len(scans) == len(lots) and all(s.result == 'ok' and not s.needs_review for s in scans)
        if clean:
            result = picking.rms_check_finish_and_validate()
            if result['status'] == 'done':
                cession = picking.rms_cession_id
                return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                    'title': cession.name, 'type': 'success',
                    'message': _("%(n)s equipo(s) en casa de %(partner)s.", n=len(lots),
                                 partner=self.partner_id.display_name),
                    'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}
        return picking.action_open_delivery_check()

    def _rms_release_lots(self, lots):
        """Los nº de serie que se mandan a depósito ya no se leen en la entrega normal del pedido."""
        self.ensure_one()
        scans = self.env['rms.delivery.scan'].sudo().search([
            ('picking_id', 'in', self.picking_ids.ids), ('lot_id', 'in', lots.ids), ('undone', '=', False)])
        pickings = scans.picking_id
        scans.write({'undone': True, 'undone_by_id': self.env.uid, 'undone_at': fields.Datetime.now()})
        for picking in pickings.filtered(lambda p: p.rms_check_state in ('ready', 'pending_admin')):
            picking.sudo().rms_check_state = 'in_progress'

    # ------------------------------------------------------------ encaminado de la entrega
    def _rms_open_lots(self):
        """{producto: [(fecha, ubicación, serie)]} de lo que sigue en casa del cliente de los depósitos de este pedido."""
        self.ensure_one()
        result = {}
        for cession in self.sudo().rms_cession_ids.filtered(lambda c: c.state != 'cancel'):
            for row in cession._rms_open_rows():
                if row['lot']:
                    result.setdefault(row['product'], []).append(
                        (row['date_in'] or fields.Datetime.now(), cession.location_dest_id, row['lot']))
        for rows in result.values():
            rows.sort(key=lambda r: (r[0], r[2].id))
        return result

    def _rms_sync_deposit_routes(self):
        """Cuadra la entrega del pedido con lo que hay en casa del cliente: las unidades que están allí salen
        de su ubicación (DEP/VTA, con esos nº de serie ya leídos) y las que no, del almacén normal. Idempotente:
        se llama al validar la salida del depósito, la vuelta, la entrega desde el depósito o la normal."""
        for order in self.sudo():
            if order.state != 'sale':
                continue
            open_lots = order._rms_open_lots()
            normal, deposit = order._rms_normal_moves(), order._rms_deposit_moves()
            changed = False
            emptied = self.env['stock.picking']
            for product in set(open_lots) | set(deposit.product_id):
                norm = normal.filtered(lambda m, p=product: m.product_id == p)
                dep = deposit.filtered(lambda m, p=product: m.product_id == p)
                total = sum((norm | dep).mapped('product_uom_qty'))
                desired = min(len(open_lots.get(product, [])), total)
                current = sum(dep.mapped('product_uom_qty'))
                if desired > current:
                    location = open_lots[product][0][1]
                    emptied |= order._rms_shift_moves(norm, desired - current, location)
                    changed = True
                elif desired < current:
                    emptied |= order._rms_shift_moves(dep, current - desired, False)
                    changed = True
            order._rms_update_line_routes()
            order._rms_preselect_lots(open_lots)
            order._rms_drop_empty_pickings(emptied)
            if changed:
                order.message_post(body=_("La entrega del pedido se ha ajustado a lo que hay en depósito."))

    def _rms_shift_moves(self, moves, qty, location):
        """Pasa `qty` unidades de `moves` a salir de `location` (DEP/VTA) o, si `location` es falso, a su sitio
        normal (almacén). Parte la línea si hace falta. Devuelve las entregas que se han quedado sin líneas."""
        self.ensure_one()
        Move = self.env['stock.move'].sudo()
        emptied = self.env['stock.picking']
        remaining = qty
        for move in moves.sorted('id'):
            if remaining <= 0:
                break
            take = min(move.product_uom_qty, remaining)
            piece = move
            if take < move.product_uom_qty:
                vals = move._split(take)
                piece = Move.create(vals)
                piece._action_confirm(merge=False)
            remaining -= take
            piece._do_unreserve()
            origin = piece.picking_id
            if location:
                ptype = self.env['stock.warehouse']._rms_deposit_warehouse(self.company_id)._rms_deposit_type('sale')
                picking = self._rms_target_picking(piece, ptype, location)
                piece.write({
                    'rms_orig_location_id': piece.location_id.id, 'rms_orig_type_id': piece.picking_type_id.id,
                    'location_id': location.id, 'picking_id': picking.id, 'picking_type_id': ptype.id})
            else:
                ptype = piece.rms_orig_type_id or self.warehouse_id.out_type_id
                source = piece.rms_orig_location_id or self.warehouse_id.lot_stock_id
                picking = self._rms_target_picking(piece, ptype, source)
                piece.write({
                    'location_id': source.id, 'picking_id': picking.id, 'picking_type_id': ptype.id,
                    'rms_orig_location_id': False, 'rms_orig_type_id': False})
            piece._action_assign()
            if piece.picking_id.state == 'draft':
                piece.picking_id.action_confirm()
            if origin and not origin.move_ids:
                emptied |= origin
        return emptied

    def _rms_target_picking(self, move, ptype, source):
        """Entrega pendiente del pedido de ese tipo (se crea si no hay) a la que pasar la línea."""
        self.ensure_one()
        picking = self.picking_ids.filtered(
            lambda p: p.state not in ('done', 'cancel') and p.picking_type_id == ptype
            and p.location_id == source and p != move.picking_id)[:1]
        if picking:
            return picking.sudo()
        origin = move.picking_id
        return self.env['stock.picking'].sudo().with_company(self.company_id).create({
            'company_id': self.company_id.id, 'partner_id': origin.partner_id.id or self.partner_shipping_id.id,
            'picking_type_id': ptype.id, 'location_id': source.id, 'location_dest_id': move.location_dest_id.id,
            'origin': self.name, 'reference_ids': [(6, 0, origin.reference_ids.ids)],
        })

    def _rms_update_line_routes(self):
        """Las líneas con algo entregado/por entregar desde un depósito llevan la ruta «Depósito <cliente>»
        (se facturan según lo entregado); las que ya no, la pierden."""
        self.ensure_one()
        route = self.env['stock.route'].sudo().search([
            ('rms_deposit_partner_id', '=', self.partner_id.commercial_partner_id.id),
            ('company_id', '=', self.company_id.id)], limit=1)
        if not route:
            return
        for line in self.order_line.filtered(lambda l: l.product_id.tracking == 'serial'):
            via_deposit = line.move_ids.filtered(
                lambda m: m.state != 'cancel' and m.picking_type_id.rms_deposit_kind == 'sale')
            if via_deposit and route not in line.route_ids:
                line.sudo().route_ids = [fields.Command.link(route.id)]
            elif not via_deposit and route in line.route_ids:
                line.sudo().route_ids = [fields.Command.unlink(route.id)]

    def _rms_preselect_lots(self, open_lots):
        """En las entregas desde depósito deja ya leídos los nº de serie que están en casa del cliente (los más
        antiguos primero); lo que ya no está allí se quita de la lectura."""
        self.ensure_one()
        deposit_pickings = self._rms_deposit_moves().picking_id.sudo()
        all_lots = self.env['stock.lot'].concat(*[r[2] for rows in open_lots.values() for r in rows])
        taken = deposit_pickings.rms_check_scan_ids.filtered(lambda s: s._occupies()).lot_id
        for picking in deposit_pickings:
            scans = picking.rms_check_scan_ids.filtered(lambda s: s._occupies())
            stale = scans.filtered(lambda s: s.lot_id and s.lot_id not in all_lots)
            if stale:
                stale.write({'undone': True, 'undone_by_id': self.env.uid, 'undone_at': fields.Datetime.now()})
                if picking.rms_check_state in ('ready', 'pending_admin'):
                    picking.rms_check_state = 'in_progress'
                scans -= stale
            for move in picking._rms_check_moves().filtered(picking._rms_is_serial):
                need = move.product_uom_qty - len(scans.filtered(lambda s: s.move_id == move))
                for _date, _loc, lot in open_lots.get(move.product_id, []):
                    if need <= 0:
                        break
                    if lot in taken:
                        continue
                    try:
                        picking.rms_check_scan(clean_code(lot.name) or lot.name)
                    except UserError:
                        break  # el checklist ya se dio por terminado: se queda como está
                    taken |= lot
                    need -= 1

    def _rms_drop_empty_pickings(self, pickings):
        """Una entrega que se quedó sin líneas porque todo pasó a (o volvió de) depósito se borra (con sus
        lecturas): ya no pertenece al pedido y quedaría en borrador, vacía."""
        self.ensure_one()
        empty = pickings.sudo().filtered(lambda p: p.state == 'draft' and not p.move_ids)
        if empty:
            empty.unlink()


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    # compute_sudo: el albarán puede ser de un pedido de otro comercial, que el usuario no lee
    rms_can_send_deposit = fields.Boolean(compute='_compute_rms_can_send_deposit', compute_sudo=True)

    @api.depends('sale_id.state', 'state', 'picking_type_id.code', 'picking_type_id.rms_deposit_kind',
                 'rms_deposit_role', 'move_ids.state')
    def _compute_rms_can_send_deposit(self):
        for picking in self:
            picking.rms_can_send_deposit = bool(
                picking.sale_id and picking.sale_id.state == 'sale' and picking.state not in ('done', 'cancel')
                and picking.picking_type_id.code == 'outgoing' and not picking.picking_type_id.rms_deposit_kind
                and not picking.rms_deposit_role
                and any(m.product_id.tracking == 'serial' for m in picking.move_ids))

    def action_rms_send_to_deposit(self):
        self.ensure_one()
        return self.sale_id.with_context(rms_picking_id=self.id).action_rms_send_to_deposit()

    def _action_done(self):
        res = super()._action_done()
        orders = self.filtered(lambda p: p.state == 'done' and not p.rms_deposit_role).sale_id.filtered(
            'rms_cession_ids')
        if orders:  # entrega desde el depósito o normal hecha: lo pendiente se cuadra con lo que queda en casa
            orders._rms_sync_deposit_routes()
        return res


class RmsOrderDepositWizard(models.TransientModel):
    """Diálogo «Enviar a depósito»: los nº de serie del almacén con casilla, marcados hasta lo pendiente."""

    _name = 'rms.order.deposit.wizard'
    _description = 'Enviar a depósito desde un pedido'

    order_id = fields.Many2one('sale.order', string='Pedido', required=True, readonly=True, ondelete='cascade')
    picking_id = fields.Many2one('stock.picking', string='Entrega', readonly=True, ondelete='cascade')
    partner_id = fields.Many2one(related='order_id.partner_id', string='Cliente')
    line_ids = fields.One2many('rms.order.deposit.pick', 'wizard_id', string='Nº de serie del almacén')
    selected_count = fields.Integer(string='Marcados', compute='_compute_selected_count')

    @api.depends('line_ids.selected')
    def _compute_selected_count(self):
        for wizard in self:
            wizard.selected_count = len(wizard.line_ids.filtered('selected'))

    def action_select_all(self):
        self.line_ids.selected = True
        return self._reopen()

    def action_select_none(self):
        self.line_ids.selected = False
        return self._reopen()

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new'}

    def action_confirm(self):
        self.ensure_one()
        lots = self.line_ids.filtered('selected').lot_id
        return self.order_id._rms_send_and_validate(lots)


class RmsOrderDepositPick(models.TransientModel):
    """Una fila por nº de serie del almacén que se puede mandar a casa del cliente, con casilla."""

    _name = 'rms.order.deposit.pick'
    _description = 'Nº de serie a enviar a depósito desde un pedido (selección)'
    _order = 'product_id, id'

    wizard_id = fields.Many2one('rms.order.deposit.wizard', string='Asistente', ondelete='cascade', index=True)
    order_id = fields.Many2one(related='wizard_id.order_id', string='Pedido')
    selected = fields.Boolean(string='Enviar')
    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='Nº de serie', readonly=True)
    location_id = fields.Many2one('stock.location', string='Ubicación', readonly=True)

    def action_send_to_deposit(self):
        orders = self.order_id
        if len(orders) != 1:
            raise UserError(_("Marca nº de serie de un solo pedido."))
        picking = orders._rms_send_lots_to_deposit(self.lot_id)
        return picking.action_open_delivery_check()
