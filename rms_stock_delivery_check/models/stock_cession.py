import operator
from datetime import timedelta

from odoo import _, api, fields, models, tools
from odoo.exceptions import UserError

ALERT_DAYS_PARAM = 'rms_stock_delivery_check.deposit_alert_days'
DEFAULT_ALERT_DAYS = 30
NOTE_CHARS = 40
OPERATORS = {'>': operator.gt, '>=': operator.ge, '<': operator.lt, '<=': operator.le, '=': operator.eq,
             '!=': operator.ne}


class StockCession(models.Model):
    """Depósitos en clientes sobre las cesiones: varias líneas, salida con
    checklist de pistola y vuelta (total o por partes) también con checklist.
    La cesión clásica de un solo producto («Confirmar y Ceder») sigue igual."""

    _inherit = 'stock.cession'

    # Con líneas de depósito el producto único de la cesión clásica sobra.
    product_id = fields.Many2one(required=False)
    rms_line_ids = fields.One2many('rms.deposit.line', 'cession_id', string='Equipos a dejar en depósito')
    rms_picking_ids = fields.One2many('stock.picking', 'rms_cession_id', string='Albaranes del depósito')
    rms_out_count = fields.Float(string='Unidades en el cliente', compute='_compute_rms_deposit', store=True)
    rms_deposit_state = fields.Selection([
        ('draft', 'Borrador'),
        ('preparing', 'Preparando salida'),
        ('out', 'En el cliente'),
        ('partial', 'Devuelto en parte'),
        ('returned', 'Devuelto todo'),
        ('closed', 'Cerrado (vendido/regularizado)'),
        ('cancel', 'Cancelado'),
    ], string='Situación del depósito', compute='_compute_rms_deposit', store=True)
    rms_quant_ids = fields.Many2many(
        'stock.quant', string='En casa del cliente', compute='_compute_rms_days_out',
        help="Lo que sigue en la ubicación del cliente según el stock real.")
    rms_days_out = fields.Integer(
        string='Días fuera', compute='_compute_rms_days_out', search='_search_rms_days_out',
        help="Días que lleva en casa del cliente el equipo que más tiempo lleva fuera.")
    rms_deposit_overdue = fields.Boolean(
        string='Depósito largo', compute='_compute_rms_deposit_overdue', search='_search_rms_deposit_overdue',
        help="Hay equipos fuera desde hace más días de los configurados para avisar.")
    rms_deposit_kind = fields.Selection([
        ('sale', 'Material para venta'),
        ('loan', 'Préstamo (se devuelve)'),
    ], string='Tipo de depósito', default='loan', tracking=True, copy=True,
        help="Sustituye a las series A/B de Sage: «Material para venta» se deja al cliente para que lo compre; "
             "«Préstamo» tiene que volver. Los depósitos anteriores a esta marca quedan sin valor (no cambia "
             "nada de su funcionamiento) y se pide al editarlos.")
    rms_last_note = fields.Char(
        string='Última nota', compute='_compute_rms_last_note', store=True,
        help="Primeros caracteres de la última nota interna del chatter (p. ej. «LP» = préstamo largo plazo).")
    rms_alert_date = fields.Datetime(string='Último aviso de depósito largo', copy=False, readonly=True)

    @api.depends('message_ids')
    def _compute_rms_last_note(self):
        note = self.env.ref('mail.mt_note')
        Message = self.env['mail.message'].sudo()
        for cession in self:
            msg = Message.search([
                ('model', '=', 'stock.cession'), ('res_id', '=', cession.id), ('subtype_id', '=', note.id),
                ('message_type', '=', 'comment')], order='id desc', limit=1) if cession.id else Message
            text = tools.html2plaintext(msg.body or '').strip() if msg else ''
            text = ' '.join(text.split())
            cession.rms_last_note = (text[:NOTE_CHARS] + '…') if len(text) > NOTE_CHARS else text

    def message_post(self, **kwargs):
        # mail.message apunta con res_id (Many2oneReference): el ORM no dispara el recálculo del almacenado
        message = super().message_post(**kwargs)
        self._compute_rms_last_note()
        return message

    def _rms_done_lines(self, role):
        """Líneas hechas de los albaranes de salida («out») o de vuelta («return») de este depósito."""
        return self.rms_picking_ids.move_line_ids.filtered(
            lambda l: l.state == 'done' and l.quantity > 0 and l.picking_id.rms_deposit_role == role)

    def _rms_open_rows(self):
        """Lo que sigue en casa del cliente, leído del STOCK REAL de su ubicación (stock.quant): lo que
        salió en los albaranes de este depósito, menos lo devuelto, acotado por lo que queda en la ubicación
        (una venta o una regularización por inventario lo quita solo). [{product, lot, qty, days, quants}]"""
        self.ensure_one()
        legacy = self._rms_is_legacy()
        sent = {} if legacy else self._rms_sent_qty()
        if legacy:
            # Depósito heredado (carga inicial): sin albaranes; lo que hay en la ubicación del cliente,
            # menos lo que ya reclaman las otras fichas del mismo cliente (que sí tienen albaranes).
            claimed = {}
            for other in self._rms_siblings():
                for key, qty in other._rms_sent_qty().items():
                    claimed[key] = claimed.get(key, 0.0) + qty
            quants = self.env['stock.quant'].sudo().search([
                ('location_id', 'child_of', self.location_dest_id.id), ('quantity', '>', 0),
                ('company_id', '=', self.company_id.id)])
            for quant in quants:
                key = (quant.product_id, quant.lot_id)
                sent[key] = sent.get(key, 0.0) + quant.quantity
            for key, qty in claimed.items():
                if key in sent:
                    sent[key] = max(sent[key] - qty, 0.0)
        if not sent:
            return []
        if not legacy:
            quants = self.env['stock.quant'].sudo().search([
                ('location_id', 'child_of', self.location_dest_id.id), ('quantity', '>', 0),
                ('company_id', '=', self.company_id.id), ('product_id', 'in', [p.id for p, _lot in sent])])
        rows = []
        for (product, lot), qty in sent.items():
            found = quants.filtered(lambda q: q.product_id == product and q.lot_id == lot)
            qty = min(qty, sum(found.mapped('quantity')))
            if qty > 0:
                dates = [d for d in found.mapped('rms_date_in') if d]
                rows.append({'product': product, 'lot': lot, 'qty': qty, 'quants': found,
                             'days': max(found.mapped('rms_days_out'), default=0),
                             'date_in': min(dates) if dates else False})
        return rows

    def _rms_sent_qty(self):
        """{(producto, serie): cantidad} que salió y no volvió según los albaranes hechos de este depósito."""
        sent = {}
        for sign, role in ((1, 'out'), (-1, 'return')):
            for line in self._rms_done_lines(role):
                key = (line.product_id, line.lot_id)
                sent[key] = sent.get(key, 0.0) + sign * line.quantity
        return sent

    def _rms_is_legacy(self):
        """Depósito heredado (carga inicial): ficha hecha sin albarán de salida detrás (sí puede tener de vuelta)."""
        self.ensure_one()
        return (self.state == 'done' and not self.picking_id
                and not self.rms_picking_ids.filtered(lambda p: p.rms_deposit_role == 'out'))

    def _rms_siblings(self):
        """Otras fichas con albaranes del mismo cliente en la misma ubicación (comparten stock)."""
        return self.sudo().search([
            ('id', '!=', self.id), ('partner_id', '=', self.partner_id.id),
            ('location_dest_id', '=', self.location_dest_id.id), ('company_id', '=', self.company_id.id),
            ('state', '!=', 'cancel')]).filtered(lambda c: c.rms_picking_ids)

    @api.depends('state', 'picking_id.state', 'rms_picking_ids.state')
    def _compute_rms_deposit(self):
        for cession in self:
            sent = sum(cession._rms_done_lines('out').mapped('quantity'))
            back = sum(cession._rms_done_lines('return').mapped('quantity'))
            open_qty = sum(row['qty'] for row in cession._rms_open_rows())
            cession.rms_out_count = open_qty
            cession.rms_sold_count = max(sent - back - open_qty, 0.0)
            if cession.state == 'cancel':
                state = 'cancel'
            elif sent:
                if open_qty:
                    state = 'partial' if back else 'out'
                else:  # no queda nada: o volvió todo, o se vendió/regularizó
                    state = 'returned' if back >= sent else 'closed'
            elif cession.picking_id and cession.picking_id.state not in ('done', 'cancel'):
                state = 'preparing'
            elif cession.state == 'done':
                state = 'out'
                if cession._rms_is_legacy() and not open_qty:  # heredado sin nada en casa del cliente
                    state = 'returned' if back else 'closed'
            else:
                state = 'draft'
            cession.rms_deposit_state = state

    def _compute_rms_days_out(self):
        for cession in self:
            rows = cession._rms_open_rows()
            cession.rms_days_out = max((row['days'] for row in rows), default=0)
            cession.rms_quant_ids = [fields.Command.set(
                [q.id for row in rows for q in row['quants']])]

    @api.model
    def _rms_alert_days(self):
        value = self.env['ir.config_parameter'].sudo().get_param(ALERT_DAYS_PARAM)
        try:
            days = int(value)
        except (TypeError, ValueError):
            days = DEFAULT_ALERT_DAYS
        return days if days > 0 else DEFAULT_ALERT_DAYS

    @api.model
    def _search_rms_days_out(self, op, value):
        if op not in OPERATORS or not isinstance(value, int):
            raise UserError(_("Búsqueda no admitida en «Días fuera»."))
        compare = OPERATORS[op]
        cessions = self.sudo().search([('rms_deposit_state', 'in', ('out', 'partial'))])
        ids = [c.id for c in cessions if compare(c.rms_days_out, value)]
        return [('id', 'in', ids)]

    @api.depends('rms_days_out', 'rms_deposit_state')
    def _compute_rms_deposit_overdue(self):
        days = self._rms_alert_days()
        for cession in self:
            cession.rms_deposit_overdue = (
                cession.rms_deposit_state in ('out', 'partial') and cession.rms_days_out > days)

    @api.model
    def _search_rms_deposit_overdue(self, op, value):
        if op not in ('=', '!='):
            raise UserError(_("Búsqueda no admitida en «Depósito largo»."))
        cessions = self.sudo().search([('rms_deposit_state', 'in', ('out', 'partial'))])
        days = self._rms_alert_days()
        ids = [c.id for c in cessions if c.rms_days_out > days]
        positive = (op == '=') == bool(value)
        return [('id', 'in' if positive else 'not in', ids)]

    # --------------------------------------------------- aviso de depósitos largos
    def _rms_alert_users(self):
        """Comercial del cliente (si no tiene, quien creó el depósito) y, si la
        empresa lo tiene configurado, el «Responsable de depósitos»."""
        self.ensure_one()
        sale_user = self.partner_id.user_id or self.partner_id.commercial_partner_id.user_id or self.create_uid
        users = sale_user | self.company_id.rms_deposit_manager_id
        return users.filtered(lambda u: u.active and not u.share)

    @api.model
    def _cron_rms_deposit_alerts(self):
        """Diaria: una actividad por depósito que lleva fuera más de N días.
        No repite mientras la anterior siga abierta; si se cierra y el depósito
        sigue fuera, vuelve a avisar pasados otros N días desde el último aviso."""
        days = self._rms_alert_days()
        now = fields.Datetime.now()
        activity_type = self.env.ref('rms_stock_delivery_check.mail_activity_type_deposit_long')
        for cession in self.sudo().search([('rms_deposit_state', 'in', ('out', 'partial'))]):
            if cession.rms_days_out <= days:
                continue
            open_alert = self.env['mail.activity'].sudo().search_count([
                ('res_model', '=', 'stock.cession'), ('res_id', '=', cession.id),
                ('activity_type_id', '=', activity_type.id)])
            if open_alert:
                continue
            if cession.rms_alert_date and cession.rms_alert_date > now - timedelta(days=days):
                continue
            for user in cession._rms_alert_users():
                cession.activity_schedule(
                    'rms_stock_delivery_check.mail_activity_type_deposit_long', user_id=user.id,
                    summary=_("Depósito de más de %s días: revisar con el cliente", days),
                    note=_("El depósito %(name)s sigue en casa de %(partner)s desde hace %(days)s días.",
                           name=cession.name, partner=cession.partner_id.name, days=cession.rms_days_out))
            cession.rms_alert_date = now

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        company = self.env['res.company'].browse(values.get('company_id')) or self.env.company
        if 'location_src_id' in fields_list and not values.get('location_src_id'):
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
            values['location_src_id'] = warehouse.lot_stock_id.id
        if 'location_dest_id' in fields_list and not values.get('location_dest_id'):
            values['location_dest_id'] = self._rms_deposit_location(company).id
        return values

    @api.model
    def _rms_deposit_location(self, company):
        """Ubicación «Depósitos en clientes» de la empresa (se crea la primera
        vez). De tránsito: el material sigue siendo nuestro, pero no cuenta como
        disponible para vender."""
        Location = self.env['stock.location'].sudo()
        location = Location.search([
            ('rms_customer_deposit', '=', True), ('company_id', '=', company.id)], limit=1)
        if not location:
            location = Location.create({
                'name': _("Depósitos en clientes"), 'usage': 'transit',
                'company_id': company.id, 'rms_customer_deposit': True,
            })
        return location

    def _rms_warehouse(self):
        self.ensure_one()
        return self.location_src_id.warehouse_id or self.env['stock.warehouse'].search(
            [('company_id', '=', self.company_id.id)], limit=1)

    def _rms_new_picking(self, role, picking_type, source, dest, quantities):
        self.ensure_one()
        if not picking_type:
            raise UserError(_("No hay un tipo de operación de almacén para este depósito."))
        picking = self.env['stock.picking'].with_company(self.company_id).create({
            'company_id': self.company_id.id,
            'partner_id': self.partner_id.id,
            'picking_type_id': picking_type.id,
            'location_id': source.id,
            'location_dest_id': dest.id,
            'origin': self.name,
            'rms_deposit_role': role,
            'rms_cession_id': self.id,
            'move_ids': [(0, 0, {
                'description_picking': _("Depósito %s", self.name),
                'company_id': self.company_id.id,
                'product_id': product.id,
                'product_uom_qty': qty,
                'product_uom': product.uom_id.id,
                'location_id': source.id,
                'location_dest_id': dest.id,
            }) for product, qty in quantities if qty > 0],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    def action_confirm(self):
        if any(cession.rms_line_ids for cession in self):
            raise UserError(_(
                "Este depósito tiene varios equipos: usa «Preparar salida con pistola» "
                "en lugar de «Confirmar y Ceder»."))
        return super().action_confirm()

    def action_rms_prepare_out(self):
        """Crea el albarán de salida del depósito (sin validar) y abre su checklist."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Este depósito ya no está en borrador."))
        if not self.rms_line_ids:
            raise UserError(_("Añade primero los equipos que se dejan en depósito."))
        if self.picking_id and self.picking_id.state not in ('done', 'cancel'):
            return self.picking_id.action_open_delivery_check()
        quantities = {}
        for line in self.rms_line_ids:
            quantities[line.product_id] = quantities.get(line.product_id, 0.0) + line.quantity
        picking = self._rms_new_picking(
            'out', self._rms_warehouse()._rms_deposit_type('out'),
            self.location_src_id, self.location_dest_id, quantities.items())
        self.sudo().write({'picking_id': picking.id})
        return picking.action_open_delivery_check()

    def action_rms_register_return(self):
        """Albarán de vuelta con lo que sigue en casa del cliente; se lee con
        la pistola lo que regresa y el resto sigue fuera."""
        self.ensure_one()
        open_return = self.rms_picking_ids.filtered(
            lambda p: p.rms_deposit_role == 'return' and p.state not in ('done', 'cancel'))[:1]
        if open_return:
            return open_return.action_open_delivery_check()
        quantities = {}
        for row in self._rms_open_rows():
            quantities[row['product']] = quantities.get(row['product'], 0.0) + row['qty']
        if not quantities:
            raise UserError(_("No queda nada de este depósito en casa del cliente."))
        picking = self._rms_new_picking(
            'return', self._rms_warehouse()._rms_deposit_type('return'),
            self.location_dest_id, self.location_src_id, quantities.items())
        return picking.action_open_delivery_check()

    def action_rms_pick_return_serials(self):
        """Elegir con casillas los nº de serie que vuelven: prepara (o reutiliza) el albarán de vuelta y abre
        el listado de lo que el cliente tiene en depósito."""
        self.ensure_one()
        self.action_rms_register_return()
        picking = self.rms_picking_ids.filtered(
            lambda p: p.rms_deposit_role == 'return' and p.state not in ('done', 'cancel'))[:1]
        if not picking._rms_customer_serial_rows():
            return picking.action_open_delivery_check()  # sin nº de serie (accesorios): directo al checklist
        return picking.action_rms_pick_serials()

    def _rms_picking_done(self, picking):
        """Al validarse la salida del depósito la ficha pasa a hecha. Lo demás (qué salió, qué volvió, qué
        sigue en casa) se lee de los albaranes y del stock: no se apunta nada aparte."""
        self.ensure_one()
        if picking.rms_deposit_role == 'out' and self.state == 'draft':
            self.write({'state': 'done', 'picking_id': picking.id})

    @api.model
    def _rms_refresh(self, company_ids):
        """Un movimiento de stock desde/hacia casa de un cliente cambia lo que hay en ella."""
        cessions = self.sudo().search([('rms_deposit_state', 'in', ('out', 'partial')),
                                       ('company_id', 'in', company_ids)])
        for name in ('rms_deposit_state', 'rms_out_count', 'rms_sold_count'):
            self.env.add_to_compute(self._fields[name], cessions)


class StockLocation(models.Model):
    _inherit = 'stock.location'

    rms_customer_deposit = fields.Boolean(
        string='Depósitos en clientes',
        help="Ubicación donde Odoo lleva el material que está en depósito en casa de un cliente.")


class ResCompany(models.Model):
    _inherit = 'res.company'

    rms_deposit_manager_id = fields.Many2one(
        'res.users', string='Responsable de depósitos',
        domain="[('share', '=', False)]",
        help="Además del comercial del cliente, recibe el aviso de los depósitos largos. "
             "Si se deja vacío, solo se avisa al comercial.")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    rms_deposit_alert_days = fields.Integer(
        string='Días para avisar de un depósito', config_parameter=ALERT_DAYS_PARAM,
        default=DEFAULT_ALERT_DAYS,
        help="Pasados estos días con material en casa del cliente se crea un aviso (una vez) "
             "para revisar el depósito con el cliente.")
    rms_deposit_manager_id = fields.Many2one(
        related='company_id.rms_deposit_manager_id', readonly=False, string='Responsable de depósitos')


class RmsDepositLine(models.Model):
    _name = 'rms.deposit.line'
    _description = 'Línea de depósito en cliente'

    cession_id = fields.Many2one('stock.cession', string='Depósito', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='cession_id.company_id', store=True)
    product_id = fields.Many2one('product.product', string='Producto', required=True)
    quantity = fields.Float(string='Cantidad', required=True, default=1.0, digits='Product Unit')

    _quantity_positive = models.Constraint('CHECK(quantity > 0)', 'La cantidad debe ser mayor que cero.')
