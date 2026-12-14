from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from markupsafe import Markup

from odoo.tools import html_escape  # noqa: F401


class RmsUnitComponent(models.Model):
    _name = 'rms.unit.component'
    _description = 'Pieza o bulto ligado a una unidad (composición)'
    _order = 'container_lot_id, kind, state, date_from desc, id desc'
    _rec_name = 'product_id'

    container_lot_id = fields.Many2one(
        'stock.lot', string='Unidad', required=True, ondelete='cascade', index=True,
        help='La unidad que contiene o a la que acompaña esta pieza.')
    company_id = fields.Many2one(
        related='container_lot_id.company_id', store=True, string='Empresa')
    kind = fields.Selection([
        ('inside', 'Lleva dentro'),
        ('accompanies', 'Le acompaña'),
    ], string='Tipo', required=True, default='inside')
    product_id = fields.Many2one(
        'product.product', string='Producto', required=True,
        help='Qué es la pieza (p. ej. tarjeta Waves, flight case).')
    lot_id = fields.Many2one(
        'stock.lot', string='Nº de serie', index=True, domain="[('product_id', '=', product_id)]",
        help='Número de serie de la pieza, si se conoce.')
    verification = fields.Selection([
        ('declared', 'Declarado'),
        ('verified', 'Verificado'),
    ], string='Verificación', required=True, default='declared',
        help='Declarado: sabido por pedido o Sage, sin abrir. Verificado: nº de serie leído.')
    origin = fields.Selection([
        ('factory', 'De fábrica'),
        ('added', 'Añadido después'),
        ('migration', 'Carga desde Sage, sin verificar'),
    ], string='Origen', required=True, default='added')
    state = fields.Selection([
        ('active', 'Activa'),
        ('removed', 'Sacado'),
        ('unlinked', 'Desvinculado'),
    ], string='Estado', required=True, default='active', index=True)
    date_from = fields.Datetime(string='Desde', default=fields.Datetime.now, required=True)
    date_to = fields.Datetime(string='Hasta')
    user_id = fields.Many2one(
        'res.users', string='Quién', default=lambda self: self.env.user)
    note = fields.Text(string='Nota')
    unlink_sale_order_id = fields.Many2one(
        'sale.order', string='Presupuesto de la desvinculación', ondelete='set null')
    unlink_charge = fields.Selection([
        ('charge', 'Se cobra aparte'),
        ('free', 'Sin cargo'),
        ('discount', 'Se descuenta del precio'),
    ], string='Desvinculación')

    # ------------------------------------------------------------------
    # Restricciones
    # ------------------------------------------------------------------
    @api.constrains('lot_id', 'container_lot_id', 'product_id', 'state')
    def _check_lot_rules(self):
        for rec in self:
            lot = rec.lot_id
            if not lot:
                continue
            if lot == rec.container_lot_id:
                raise ValidationError(_('Una unidad no puede ser pieza de sí misma (%s).', lot.display_name))
            if lot.product_id != rec.product_id:
                raise ValidationError(_(
                    'El nº de serie %(lot)s es del producto %(p1)s, no de %(p2)s.',
                    lot=lot.display_name, p1=lot.product_id.display_name, p2=rec.product_id.display_name))
            if rec.state != 'active':
                continue
            other = self.sudo().search([
                ('lot_id', '=', lot.id), ('state', '=', 'active'), ('id', '!=', rec.id),
            ], limit=1)
            if other:
                raise ValidationError(_(
                    "El nº de serie '%(lot)s' ya está activo dentro de la unidad '%(unit)s'. "
                    "Sácalo de allí antes de ponerlo aquí.",
                    lot=lot.display_name, unit=other.container_lot_id.display_name))
            # Ciclos: la unidad contenedora no puede estar ya dentro de esta pieza.
            parent = rec.container_lot_id
            seen = set()
            while parent and parent.id not in seen:
                seen.add(parent.id)
                if parent == lot:
                    raise ValidationError(_(
                        "'%s' ya contiene a esta unidad: la composición sería circular.", lot.display_name))
                comp = self.sudo().search([
                    ('lot_id', '=', parent.id), ('state', '=', 'active')], limit=1)
                parent = comp.container_lot_id

    @api.constrains('lot_id', 'container_lot_id')
    def _check_company(self):
        for rec in self:
            lot_company = rec.lot_id.company_id
            if lot_company and lot_company != rec.container_lot_id.company_id:
                raise ValidationError(_(
                    "El nº de serie '%(lot)s' es de la empresa %(c1)s y la unidad '%(unit)s' es de %(c2)s. "
                    "Deben ser de la misma empresa.",
                    lot=rec.lot_id.display_name, c1=lot_company.name, unit=rec.container_lot_id.display_name,
                    c2=rec.container_lot_id.company_id.name or _('ninguna')))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            if vals.get('lot_id'):
                vals['verification'] = 'verified'
        records = super().create(vals_list)
        if not self.env.context.get('no_composition_log'):
            for rec in records:
                rec._post_change(_('Añadida pieza «%s» (%s).', rec._label(), rec._kind_label()))
        return records

    def write(self, vals):
        vals = dict(vals)
        if vals.get('lot_id'):
            vals['verification'] = 'verified'
        return super().write(vals)

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    def _kind_label(self):
        return dict(self._fields['kind'].selection).get(self.kind, '')

    def _label(self):
        self.ensure_one()
        text = self.product_id.display_name
        if self.lot_id:
            text += ' · %s' % self.lot_id.name
        return text

    def _short_label(self):
        """Nombre corto para el resumen de composición."""
        self.ensure_one()
        return (self.product_id.product_tmpl_id.rms_component_label
                or self.product_id.default_code
                or self.product_id.name)

    def _post_change(self, text):
        """Publica el cambio en el chatter del contenedor y de la pieza (si tiene lote)."""
        self.ensure_one()
        # Markup: si no, el chatter escapa el HTML y enseña «<i>» como texto.
        body = Markup('%s <i>(%s, %s)</i>') % (
            text, self.env.user.name,
            fields.Datetime.to_string(fields.Datetime.context_timestamp(self, fields.Datetime.now()))[:16])
        lots = self.container_lot_id | self.lot_id
        for lot in lots:
            lot.sudo().message_post(body=body)

    @api.model
    def _get_or_create_lot(self, product, name, company):
        """Busca el lote `name` del producto (en la empresa) o lo crea."""
        name = (name or '').strip()
        if not name:
            raise UserError(_('Indica el nº de serie.'))
        lot = self.env['stock.lot'].sudo().search([
            ('product_id', '=', product.id), ('name', '=', name),
            ('company_id', 'in', [company.id, False]),
        ], limit=1)
        if not lot:
            lot = self.env['stock.lot'].sudo().create({
                'name': name, 'product_id': product.id, 'company_id': company.id,
            })
        return lot

    # ------------------------------------------------------------------
    # Cambios de estado (los usan los asistentes)
    # ------------------------------------------------------------------
    def _apply_removed(self, note=None):
        self.ensure_one()
        vals = {'state': 'removed', 'date_to': fields.Datetime.now()}
        if note:
            vals['note'] = ((self.note + '\n') if self.note else '') + note
        self.write(vals)

    def _apply_unlinked(self, order, charge, note=None):
        self.ensure_one()
        vals = {
            'state': 'unlinked', 'date_to': fields.Datetime.now(),
            'unlink_sale_order_id': order.id if order else False,
            'unlink_charge': charge,
        }
        if note:
            vals['note'] = ((self.note + '\n') if self.note else '') + note
        self.write(vals)

    def _apply_relink(self, note=None):
        self.ensure_one()
        new = self.with_context(no_composition_log=True).create({
            'container_lot_id': self.container_lot_id.id,
            'kind': self.kind,
            'product_id': self.product_id.id,
            'lot_id': self.lot_id.id,
            'verification': self.verification,
            'origin': self.origin,
            'note': note or False,
        })
        return new

    # ------------------------------------------------------------------
    # Acciones de fila
    # ------------------------------------------------------------------
    def _open_wizard(self, model, name):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_component_id': self.id},
        }

    def action_open_remove_wizard(self):
        self.ensure_one()
        if self.state != 'active' or self.kind != 'inside':
            raise UserError(_('Solo se pueden sacar piezas activas de tipo «Lleva dentro».'))
        return self._open_wizard('rms.unit.component.remove.wizard', _('Sacar pieza'))

    def action_open_unlink_wizard(self):
        self.ensure_one()
        if self.state != 'active' or self.kind != 'accompanies':
            raise UserError(_('Solo se pueden desvincular accesorios activos de tipo «Le acompaña».'))
        return self._open_wizard('rms.unit.component.unlink.wizard', _('Desvincular'))

    def action_open_relink_wizard(self):
        self.ensure_one()
        if self.state != 'unlinked':
            raise UserError(_('Solo se puede volver a vincular una línea desvinculada.'))
        return self._open_wizard('rms.unit.component.relink.wizard', _('Volver a vincular'))
