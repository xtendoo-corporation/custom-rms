from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from .stock_lot import ACTIVE_BUNDLE_STATES

# Situaciones de la serie (rms_sale_reservation) en las que la caja está cogida por un presupuesto o pedido:
# reservada, en gracia, pedido confirmado o ya entregada (vendida). Una entrega devuelta o liberada
# a mano (rms_released) no cuenta.
TAKEN_SERIAL_STATUSES = ('active', 'grace', 'confirmed', 'delivered')


class RmsUnitBundle(models.Model):
    _name = 'rms.unit.bundle'
    _description = 'Paquete de 2ª mano'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Nombre', required=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Empresa', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', string='Moneda')
    state = fields.Selection([
        ('draft', 'Propuesto'),
        ('approved', 'Aprobado por Dirección'),
        ('reserved', 'En presupuesto'),
        ('sold', 'Vendido'),
        ('cancel', 'Anulado'),
    ], string='Estado', required=True, default='draft', tracking=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Aprobado por', readonly=True, copy=False)
    approved_date = fields.Datetime(string='Fecha de aprobación', readonly=True, copy=False)
    line_ids = fields.One2many('rms.unit.bundle.line', 'bundle_id', string='Líneas', copy=True)
    price_total = fields.Monetary(
        string='Precio total', currency_field='currency_id', tracking=True,
        help='Precio del paquete completo, puesto a mano.')
    allocated_total = fields.Monetary(
        string='Total repartido', currency_field='currency_id', compute='_compute_allocated_total')
    allocation_mismatch = fields.Boolean(compute='_compute_allocated_total')
    sale_order_id = fields.Many2one(
        'sale.order', string='Presupuesto', readonly=True, copy=False, ondelete='set null', tracking=True)
    sale_user_id = fields.Many2one(related='sale_order_id.user_id', string='Comercial')
    show_piece_prices = fields.Boolean(
        string='Mostrar precio por pieza al cliente', default=True,
        help='Si se desmarca, en el presupuesto impreso las piezas salen sin precio y solo se ve el total del paquete.')
    availability = fields.Selection([
        ('available', 'Disponible'),
        ('blocked', 'No disponible'),
    ], string='Disponibilidad', compute='_compute_availability', search='_search_availability',
        help='Una caja puede estar en varios paquetes: si se reserva o se vende en otro presupuesto, '
             'este paquete deja de estar disponible hasta que se libere.')
    blocked_reason = fields.Char(string='Motivo', compute='_compute_availability')
    completeness = fields.Selection([
        ('complete', 'Completo'),
        ('incomplete', 'Incompleto'),
        ('dispersed', 'Disperso'),
        ('unknown', 'Sin stock cargado'),
    ], string='Completitud', compute='_compute_completeness')

    # ------------------------------------------------------------------
    # Calculados
    # ------------------------------------------------------------------
    @api.depends('line_ids.internal_price', 'line_ids.quantity', 'price_total')
    def _compute_allocated_total(self):
        for bundle in self:
            total = sum(line.internal_price * line.quantity for line in bundle.line_ids)
            bundle.allocated_total = total
            bundle.allocation_mismatch = bool(bundle.line_ids) and bool(
                bundle.currency_id.compare_amounts(total, bundle.price_total))

    def _taken_serials(self):
        """Series de presupuestos/pedidos que tienen cogidas las cajas de estos paquetes."""
        lots = self.line_ids.lot_id
        if not lots:
            return self.env['sale.order.line.serial'].sudo()
        return self.env['sale.order.line.serial'].sudo().search([
            ('lot_id', 'in', lots.ids),
            ('rms_status', 'in', TAKEN_SERIAL_STATUSES),
            ('rms_released', '=', False),
        ])

    @api.depends('state', 'line_ids.lot_id')
    def _compute_availability(self):
        """La unidad manda: si una caja está reservada o vendida fuera de este paquete, el paquete no
        está disponible. Se calcula al momento, así que al caducar o cancelarse la otra reserva vuelve
        a estar disponible sin hacer nada."""
        by_lot = defaultdict(list)
        for serial in self._taken_serials():
            by_lot[serial.lot_id.id].append(serial)
        for bundle in self:
            if bundle.state not in ACTIVE_BUNDLE_STATES:
                bundle.availability = False
                bundle.blocked_reason = False
                continue
            reasons = []
            for lot in bundle.line_ids.lot_id:
                others = [s for s in by_lot.get(lot.id, [])
                          if s.sale_order_line_id.rms_bundle_id != bundle]
                if others:
                    reasons.append(bundle._taken_reason(lot, others[0]))
            bundle.availability = 'blocked' if reasons else 'available'
            bundle.blocked_reason = '; '.join(reasons) or False

    def _taken_reason(self, lot, serial):
        # Sin cliente (privacidad, igual que rms_sale_reservation): presupuesto, paquete y comercial.
        other_bundle = serial.sale_order_line_id.rms_bundle_id
        sold = serial.rms_status in ('confirmed', 'delivered')
        values = {
            'lot': lot.name,
            'order': serial.rms_order_name or '',
            'bundle': other_bundle.name or '',
            'user': serial.rms_user_id.name or _('sin comercial'),
        }
        if other_bundle:
            if sold:
                return _('la caja %(lot)s está vendida en %(order)s (paquete «%(bundle)s»)', **values)
            return _('la caja %(lot)s está reservada en %(order)s (paquete «%(bundle)s», %(user)s)', **values)
        if sold:
            return _('la caja %(lot)s está vendida en %(order)s', **values)
        return _('la caja %(lot)s está reservada en %(order)s (%(user)s)', **values)

    def _search_availability(self, operator, value):
        if operator not in ('=', '!='):
            raise UserError(_('Operación no admitida para la disponibilidad.'))
        bundles = self.search([('state', 'in', ACTIVE_BUNDLE_STATES)])
        matching = bundles.filtered(lambda b: b.availability == value)
        return [('id', 'in' if operator == '=' else 'not in', matching.ids)]

    @api.depends('line_ids.lot_id', 'line_ids.product_id', 'line_ids.quantity')
    def _compute_completeness(self):
        Quant = self.env['stock.quant'].sudo()
        for bundle in self:
            serial_lines = bundle.line_ids.filtered('lot_id')
            if not serial_lines:
                bundle.completeness = 'unknown'
                continue
            quants = Quant.search([
                ('lot_id', 'in', serial_lines.lot_id.ids), ('quantity', '>', 0),
                ('location_id.usage', '=', 'internal')])
            locations = set()
            missing = False
            for lot in serial_lines.lot_id:
                lot_quants = quants.filtered(lambda q, lot=lot: q.lot_id == lot)
                if not lot_quants:
                    missing = True
                    break
                locations.add(lot_quants[0].location_id.id)
            if missing:
                bundle.completeness = 'unknown'
            elif len(locations) > 1:
                bundle.completeness = 'dispersed'
            else:
                location = self.env['stock.location'].browse(locations.pop())
                incomplete = False
                for line in bundle.line_ids.filtered(lambda l: not l.lot_id):
                    available = sum(Quant.search([
                        ('product_id', '=', line.product_id.id),
                        ('location_id', 'child_of', location.id)]).mapped('quantity'))
                    if available < line.quantity:
                        incomplete = True
                        break
                bundle.completeness = 'incomplete' if incomplete else 'complete'

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    def write(self, vals):
        if 'price_total' in vals and any(b.state != 'draft' for b in self):
            raise UserError(_('El precio total solo se puede cambiar mientras el paquete está «Propuesto».'))
        res = super().write(vals)
        if 'show_piece_prices' in vals:
            for bundle in self.filtered(lambda b: b.sale_order_id and b.state == 'reserved'):
                bundle._sync_section_collapse()
        return res

    def unlink(self):
        if any(b.state in ('reserved', 'sold') for b in self):
            raise UserError(_('No se puede borrar un paquete que está en un presupuesto o vendido.'))
        return super().unlink()

    def _sync_section_collapse(self):
        self.ensure_one()
        sections = self.env['sale.order.line'].sudo().search([
            ('rms_bundle_id', '=', self.id), ('display_type', '=', 'line_section'),
            ('order_id', '=', self.sale_order_id.id)])
        sections.write({'collapse_prices': not self.show_piece_prices})

    # ------------------------------------------------------------------
    # Flujo de estados
    # ------------------------------------------------------------------
    def action_approve(self):
        self.env['rms.director.helper'].check_manager(
            _('Solo Dirección puede aprobar un paquete.'))
        for bundle in self:
            if bundle.state != 'draft':
                raise UserError(_('El paquete «%s» no está en estado «Propuesto».', bundle.name))
            if not bundle.line_ids:
                raise UserError(_('El paquete «%s» no tiene líneas.', bundle.name))
            if bundle.price_total <= 0:
                raise UserError(_('Indica el precio total del paquete «%s» antes de aprobarlo.', bundle.name))
            bundle.line_ids._check_lot_allowed()
            bundle.write({
                'state': 'approved',
                'approved_by_id': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
            bundle.message_post(body=_(
                'Paquete aprobado por %(user)s por %(price)s.',
                user=self.env.user.name, price=bundle.currency_id.format(bundle.price_total)))
            if bundle.allocation_mismatch:
                bundle.message_post(body=_(
                    'Aviso: el reparto interno (%(alloc)s) no coincide con el precio total (%(total)s).',
                    alloc=bundle.currency_id.format(bundle.allocated_total),
                    total=bundle.currency_id.format(bundle.price_total)))
        return True

    def action_back_to_draft(self):
        self.env['rms.director.helper'].check_manager(
            _('Solo Dirección puede devolver un paquete a propuesta.'))
        for bundle in self:
            if bundle.state != 'approved':
                raise UserError(_(
                    'Solo se puede volver a propuesta un paquete «Aprobado» (el paquete «%s» no lo está).',
                    bundle.name))
            bundle.write({'state': 'draft', 'approved_by_id': False, 'approved_date': False})
            bundle.message_post(body=_('Paquete devuelto a propuesta por %s.', self.env.user.name))
        return True

    def action_cancel(self):
        self.env['rms.director.helper'].check_manager(
            _('Solo Dirección puede anular un paquete.'))
        for bundle in self:
            if bundle.state in ('reserved', 'sold'):
                raise UserError(_(
                    'El paquete «%s» está en un presupuesto o vendido; no se puede anular.', bundle.name))
            bundle.write({'state': 'cancel'})
            bundle.message_post(body=_('Paquete anulado por %s.', self.env.user.name))
        return True

    def action_distribute(self):
        """Reparte price_total entre las líneas con serie (según precio custom o a partes iguales)."""
        for bundle in self:
            if bundle.state != 'draft':
                raise UserError(_('Solo se puede repartir con el paquete en estado «Propuesto».'))
            if bundle.price_total <= 0:
                raise UserError(_('Indica primero el precio total del paquete.'))
            serial_lines = bundle.line_ids.filtered('lot_id')
            if not serial_lines:
                raise UserError(_('El paquete no tiene líneas con número de serie que repartir.'))
            fixed = sum(l.internal_price * l.quantity for l in bundle.line_ids - serial_lines)
            remaining = bundle.price_total - fixed
            if remaining < 0:
                raise UserError(_(
                    'Las líneas sin serie (%(fixed)s) ya superan el precio total del paquete.',
                    fixed=bundle.currency_id.format(fixed)))
            weights = [max(l.lot_id.custom_price, 0.0) for l in serial_lines]
            if sum(weights) <= 0:
                weights = [1.0] * len(serial_lines)
            total_weight = sum(weights)
            currency = bundle.currency_id
            assigned = 0.0
            for index, (line, weight) in enumerate(zip(serial_lines, weights)):
                if index == len(serial_lines) - 1:
                    amount = currency.round(remaining - assigned)
                else:
                    amount = currency.round(remaining * weight / total_weight)
                    assigned += amount
                line.internal_price = amount
        return True

    def action_propose_change(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Proponer cambio a Dirección'),
            'res_model': 'rms.unit.bundle.propose.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_bundle_id': self.id},
        }

    def action_add_to_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Añadir a presupuesto'),
            'res_model': 'rms.unit.bundle.add.order.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_bundle_id': self.id},
        }

    def action_open_sale_order(self):
        self.ensure_one()
        return self.sale_order_id.get_formview_action()

    # ------------------------------------------------------------------
    # Enlace con presupuestos
    # ------------------------------------------------------------------
    def _release_from_order(self, reason):
        """El presupuesto ya no retiene el paquete: vuelve a «Aprobado»."""
        for bundle in self.filtered(lambda b: b.state == 'reserved'):
            order = bundle.sale_order_id
            bundle.write({'state': 'approved', 'sale_order_id': False})
            bundle.message_post(body=_(
                'Paquete liberado del presupuesto %(order)s: %(reason)s.',
                order=order.name or '', reason=reason))

    def _mark_sold(self):
        for bundle in self.filtered(lambda b: b.state == 'reserved'):
            bundle.write({'state': 'sold'})
            bundle.message_post(body=_(
                'Paquete vendido en el pedido %s.', bundle.sale_order_id.name or ''))
            # Avisa en los otros paquetes que compartían alguna caja: ya no se podrán vender.
            others = self.env['rms.unit.bundle.line'].sudo().search([
                ('lot_id', 'in', bundle.line_ids.lot_id.ids),
                ('bundle_id', '!=', bundle.id),
                ('bundle_id.state', 'in', ACTIVE_BUNDLE_STATES),
            ]).bundle_id
            for other in others:
                shared = other.line_ids.lot_id & bundle.line_ids.lot_id
                other.message_post(body=_(
                    'Las cajas %(lots)s se han vendido en el paquete «%(bundle)s» (pedido %(order)s): '
                    'este paquete ya no está disponible.',
                    lots=', '.join(shared.mapped('name')), bundle=bundle.name,
                    order=bundle.sale_order_id.name or ''))


class RmsUnitBundleLine(models.Model):
    _name = 'rms.unit.bundle.line'
    _description = 'Línea de paquete de 2ª mano'
    _order = 'bundle_id, sequence, id'

    bundle_id = fields.Many2one(
        'rms.unit.bundle', string='Paquete', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(related='bundle_id.company_id', store=True, string='Empresa')
    currency_id = fields.Many2one(related='bundle_id.currency_id')
    lot_id = fields.Many2one(
        'stock.lot', string='Nº de serie', index=True, domain="[('product_id', '=?', product_id)]")
    product_id = fields.Many2one(
        'product.product', string='Producto', compute='_compute_product_quantity',
        store=True, readonly=False, precompute=True)
    quantity = fields.Float(
        string='Cantidad', digits='Product Unit', default=1.0,
        compute='_compute_product_quantity', store=True, readonly=False, precompute=True)
    internal_price = fields.Monetary(
        string='Reparto interno', currency_field='currency_id',
        help='Precio unitario asignado a esta línea dentro del total del paquete.')
    note = fields.Char(string='Nota')

    @api.depends('lot_id')
    def _compute_product_quantity(self):
        for line in self:
            if line.lot_id:
                line.product_id = line.lot_id.product_id
                line.quantity = 1.0
            else:
                line.product_id = line.product_id
                line.quantity = line.quantity or 1.0

    @api.constrains('lot_id', 'product_id', 'quantity')
    def _check_line(self):
        for line in self:
            if not line.lot_id and not line.product_id:
                raise ValidationError(_('Cada línea necesita un nº de serie o un producto.'))
            if line.quantity <= 0:
                raise ValidationError(_('La cantidad debe ser mayor que cero.'))
            if line.lot_id and line.quantity != 1.0:
                raise ValidationError(_('Una línea con nº de serie es siempre de cantidad 1.'))
            if line.lot_id and line.lot_id.product_id != line.product_id:
                raise ValidationError(_('El nº de serie no corresponde al producto de la línea.'))

    def _check_lot_allowed(self):
        """Estado del lote y que no se repita dentro del mismo paquete. Una caja SÍ puede estar en
        varios paquetes: al reservarse o venderse en uno, los demás quedan «No disponible»."""
        for line in self.filtered('lot_id'):
            code = line.lot_id.product_state_id.code
            if code == 'demo':
                raise ValidationError(_(
                    "El nº de serie '%s' está en estado Demo: las unidades Demo nunca se venden.",
                    line.lot_id.name))
            if code == 'new':
                raise ValidationError(_(
                    "El nº de serie '%s' está en estado Nuevo: los paquetes son solo para 2ª mano "
                    "(Ex-Demo, 2ª Mano o Descontinuado). Cámbiale el estado antes.", line.lot_id.name))
            repeated = line.bundle_id.line_ids.filtered(
                lambda l, line=line: l.lot_id == line.lot_id and l != line)
            if repeated:
                raise ValidationError(_(
                    "El nº de serie '%s' está repetido en el paquete.", line.lot_id.name))

    @api.constrains('lot_id', 'bundle_id')
    def _constrain_lot_allowed(self):
        self._check_lot_allowed()

    def _check_bundle_editable(self):
        if any(line.bundle_id.state != 'draft' for line in self):
            raise UserError(_(
                'Las líneas solo se pueden cambiar con el paquete «Propuesto». '
                'Usa «Proponer cambio a Dirección».'))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._check_bundle_editable()
        return records

    def write(self, vals):
        self._check_bundle_editable()
        return super().write(vals)

    def unlink(self):
        self._check_bundle_editable()
        return super().unlink()
