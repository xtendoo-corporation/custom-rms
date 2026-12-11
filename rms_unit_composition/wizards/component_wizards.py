from odoo import api, fields, models, _
from odoo.exceptions import UserError


class RmsUnitComponentAddWizard(models.TransientModel):
    _name = 'rms.unit.component.add.wizard'
    _description = 'Añadir pieza a una unidad'

    container_lot_id = fields.Many2one('stock.lot', string='Unidad', required=True, readonly=True)
    product_id = fields.Many2one('product.product', string='Producto', required=True)
    kind = fields.Selection([
        ('inside', 'Lleva dentro'),
        ('accompanies', 'Le acompaña'),
    ], string='Tipo', required=True, default='inside')
    lot_id = fields.Many2one(
        'stock.lot', string='Nº de serie existente', domain="[('product_id', '=', product_id)]")
    serial_name = fields.Char(
        string='o escribir nº de serie',
        help='Si el nº de serie no existe para este producto, se crea.')
    origin = fields.Selection([
        ('factory', 'De fábrica'),
        ('added', 'Añadido después'),
        ('migration', 'Carga desde Sage, sin verificar'),
    ], string='Origen', required=True, default='added')
    note = fields.Text(string='Nota')
    lock_reason = fields.Char(compute='_compute_lock_reason')
    is_manager = fields.Boolean(compute='_compute_lock_reason')

    @api.depends('container_lot_id')
    def _compute_lock_reason(self):
        is_manager = self.env['rms.director.helper'].is_manager()
        for wiz in self:
            wiz.is_manager = is_manager
            reason = wiz.container_lot_id._composition_lock_reason() if wiz.container_lot_id else False
            wiz.lock_reason = reason and not is_manager and _(
                'Esta unidad está ofrecida %s. Pide a Dirección que apruebe el cambio.', reason) or False

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.lot_id and self.lot_id.product_id != self.product_id:
            self.lot_id = False

    def _description_text(self):
        self.ensure_one()
        text = _('Añadir «%(product)s» (%(kind)s) a %(unit)s',
                 product=self.product_id.display_name,
                 kind=dict(self._fields['kind'].selection)[self.kind],
                 unit=self.container_lot_id.display_name)
        if self.lot_id or self.serial_name:
            text += _(', nº de serie %s', self.lot_id.name or self.serial_name)
        return text

    def action_request_director(self):
        self.ensure_one()
        self.env['rms.director.helper'].request_approval(
            self.container_lot_id, _('Aprobar cambio de composición'), self._description_text())
        return {'type': 'ir.actions.act_window_close'}

    def action_confirm(self):
        self.ensure_one()
        container = self.container_lot_id
        container._check_composition_change_allowed()
        Component = self.env['rms.unit.component']
        lot = self.lot_id
        if not lot and self.serial_name:
            lot = Component._get_or_create_lot(self.product_id, self.serial_name, container.company_id)
        Component.create({
            'container_lot_id': container.id,
            'kind': self.kind,
            'product_id': self.product_id.id,
            'lot_id': lot.id,
            'origin': self.origin,
            'note': self.note,
        })
        return {'type': 'ir.actions.act_window_close'}


class RmsUnitComponentRemoveWizard(models.TransientModel):
    _name = 'rms.unit.component.remove.wizard'
    _description = 'Sacar pieza de una unidad'

    component_id = fields.Many2one('rms.unit.component', string='Pieza', required=True, readonly=True)
    container_lot_id = fields.Many2one(related='component_id.container_lot_id')
    product_id = fields.Many2one(related='component_id.product_id')
    has_lot = fields.Boolean(compute='_compute_has_lot')
    destination = fields.Selection([
        ('stock', 'A stock, como pieza suelta'),
        ('other', 'A otra unidad'),
    ], string='Destino', required=True, default='stock')
    target_lot_id = fields.Many2one('stock.lot', string='Unidad de destino')
    serial_name = fields.Char(string='Nº de serie de la pieza')
    new_state_id = fields.Many2one('product.state', string='Estado de la pieza suelta', required=True)
    new_state_code = fields.Char(related='new_state_id.code')
    confirm_unused = fields.Boolean(string='Confirmo que la pieza no se ha usado nunca')
    note = fields.Text(string='Nota')
    lock_reason = fields.Char(compute='_compute_lock_reason')
    is_manager = fields.Boolean(compute='_compute_lock_reason')

    @api.depends('component_id.lot_id')
    def _compute_has_lot(self):
        for wiz in self:
            wiz.has_lot = bool(wiz.component_id.lot_id)

    @api.depends('component_id')
    def _compute_lock_reason(self):
        is_manager = self.env['rms.director.helper'].is_manager()
        for wiz in self:
            wiz.is_manager = is_manager
            container = wiz.component_id.container_lot_id
            reason = container._composition_lock_reason() if container else False
            wiz.lock_reason = reason and not is_manager and _(
                'Esta unidad está ofrecida %s. Pide a Dirección que apruebe el cambio.', reason) or False

    def action_request_director(self):
        self.ensure_one()
        comp = self.component_id
        text = _('Sacar «%(piece)s» de %(unit)s', piece=comp._label(), unit=comp.container_lot_id.display_name)
        if self.destination == 'other' and self.target_lot_id:
            text += _(' y pasarla a %s', self.target_lot_id.display_name)
        self.env['rms.director.helper'].request_approval(
            comp.container_lot_id, _('Aprobar cambio de composición'), text)
        return {'type': 'ir.actions.act_window_close'}

    def action_confirm(self):
        self.ensure_one()
        comp = self.component_id
        container = comp.container_lot_id
        if comp.state != 'active' or comp.kind != 'inside':
            raise UserError(_('Solo se pueden sacar piezas activas de tipo «Lleva dentro».'))
        container._check_composition_change_allowed()
        if not self.new_state_id:
            raise UserError(_('Elige el estado de la pieza suelta.'))
        if self.new_state_id.code == 'new' and not self.confirm_unused:
            raise UserError(_(
                'Una pieza que ha estado dentro de una unidad no puede quedar como «Nuevo» '
                'salvo que confirmes que no se ha usado nunca.'))
        target = self.env['stock.lot']
        if self.destination == 'other':
            target = self.target_lot_id
            if not target:
                raise UserError(_('Elige la unidad de destino.'))
            if target == container:
                raise UserError(_('La unidad de destino es la misma de la que sacas la pieza.'))
            if target == comp.lot_id:
                raise UserError(_('Una unidad no puede ser pieza de sí misma.'))
        lot = comp.lot_id
        if not lot:
            if not self.serial_name:
                raise UserError(_('La pieza no tiene nº de serie: indica el nº de serie para sacarla.'))
            lot = self.env['rms.unit.component']._get_or_create_lot(
                comp.product_id, self.serial_name, container.company_id)
        elsewhere = self.env['rms.unit.component'].sudo().search([
            ('lot_id', '=', lot.id), ('state', '=', 'active'), ('id', '!=', comp.id)], limit=1)
        if elsewhere:
            raise UserError(_(
                "El nº de serie '%(lot)s' ya está activo dentro de la unidad '%(unit)s'.",
                lot=lot.name, unit=elsewhere.container_lot_id.display_name))
        lot.sudo().write({'product_state_id': self.new_state_id.id})
        comp._apply_removed(self.note)
        comp.write({'lot_id': lot.id})
        if target:
            new = self.env['rms.unit.component'].with_context(no_composition_log=True).create({
                'container_lot_id': target.id,
                'kind': 'inside',
                'product_id': comp.product_id.id,
                'lot_id': lot.id,
                'origin': 'added',
                'note': self.note,
            })
            comp._post_change(_(
                'Pieza «%(piece)s» sacada de %(unit)s y pasada a %(target)s.',
                piece=comp._label(), unit=container.display_name, target=target.display_name))
            new._post_change(_(
                'Pieza «%(piece)s» añadida, procedente de %(unit)s.',
                piece=new._label(), unit=container.display_name))
        else:
            comp._post_change(_(
                'Pieza «%(piece)s» sacada de %(unit)s a stock como pieza suelta (estado %(state)s).',
                piece=comp._label(), unit=container.display_name, state=self.new_state_id.name))
        return {'type': 'ir.actions.act_window_close'}


class RmsUnitComponentUnlinkWizard(models.TransientModel):
    _name = 'rms.unit.component.unlink.wizard'
    _description = 'Desvincular accesorio de una unidad'

    component_id = fields.Many2one('rms.unit.component', string='Accesorio', required=True, readonly=True)
    sale_order_id = fields.Many2one('sale.order', string='Presupuesto')
    unlink_charge = fields.Selection([
        ('charge', 'Se cobra aparte'),
        ('free', 'Sin cargo'),
        ('discount', 'Se descuenta del precio'),
    ], string='Condición', required=True)
    note = fields.Text(string='Nota')

    def action_confirm(self):
        self.ensure_one()
        comp = self.component_id
        if comp.state != 'active' or comp.kind != 'accompanies':
            raise UserError(_('Solo se pueden desvincular accesorios activos de tipo «Le acompaña».'))
        if not self.unlink_charge:
            raise UserError(_('Indica si se cobra, no tiene cargo o se descuenta.'))
        comp._apply_unlinked(self.sale_order_id, self.unlink_charge, self.note)
        comp._post_change(_(
            'Accesorio «%(piece)s» desvinculado de %(unit)s (%(charge)s).',
            piece=comp._label(), unit=comp.container_lot_id.display_name,
            charge=dict(self._fields['unlink_charge'].selection)[self.unlink_charge]))
        return {'type': 'ir.actions.act_window_close'}


class RmsUnitComponentRelinkWizard(models.TransientModel):
    _name = 'rms.unit.component.relink.wizard'
    _description = 'Volver a vincular un accesorio'

    component_id = fields.Many2one('rms.unit.component', string='Línea desvinculada', required=True, readonly=True)
    note = fields.Text(string='Nota')

    def action_confirm(self):
        self.ensure_one()
        comp = self.component_id
        if comp.state != 'unlinked':
            raise UserError(_('Solo se puede volver a vincular una línea desvinculada.'))
        new = comp._apply_relink(self.note)
        new._post_change(_(
            'Accesorio «%(piece)s» vuelto a vincular a %(unit)s.',
            piece=new._label(), unit=new.container_lot_id.display_name))
        return {'type': 'ir.actions.act_window_close'}
