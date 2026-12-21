from odoo import api, fields, models, _
from odoo.exceptions import UserError

# Estados de paquete en los que la unidad se considera «ofrecida».
ACTIVE_BUNDLE_STATES = ('draft', 'approved', 'reserved')


class StockLot(models.Model):
    _inherit = 'stock.lot'

    component_ids = fields.One2many(
        'rms.unit.component', 'container_lot_id', string='Composición actual',
        domain=[('state', '=', 'active')])
    component_inside_ids = fields.One2many(
        'rms.unit.component', 'container_lot_id', string='Lleva dentro',
        domain=[('kind', '=', 'inside'), ('state', '=', 'active')])
    component_accompany_ids = fields.One2many(
        'rms.unit.component', 'container_lot_id', string='Le acompaña',
        domain=[('kind', '=', 'accompanies'), ('state', '=', 'active')])
    component_history_ids = fields.One2many(
        'rms.unit.component', 'container_lot_id', string='Historial de composición')
    component_count = fields.Integer(string='Piezas', compute='_compute_component_count')
    came_with_accessory = fields.Boolean(
        string='Vino con accesorio de fábrica', compute='_compute_composition_summary', store=True,
        help='Alguna vez tuvo un accesorio «Le acompaña» de origen fábrica (aunque se desvinculara).')
    composition_summary = fields.Char(
        string='Composición', compute='_compute_composition_summary', store=True)
    mounted_in_lot_id = fields.Many2one(
        'stock.lot', string='Montada en', compute='_compute_mounted_in_lot_id')
    bundle_line_ids = fields.One2many('rms.unit.bundle.line', 'lot_id', string='Líneas de paquete')
    active_bundle_id = fields.Many2one(
        'rms.unit.bundle', string='Paquete activo', compute='_compute_active_bundle_id',
        help='El paquete en presupuesto si lo hay; si no, el primero de los activos.')
    active_bundle_ids = fields.Many2many(
        'rms.unit.bundle', string='Paquetes activos', compute='_compute_active_bundle_id')

    @api.depends('component_ids')
    def _compute_component_count(self):
        for lot in self:
            lot.component_count = len(lot.component_ids)

    @api.depends(
        'component_history_ids.state', 'component_history_ids.kind', 'component_history_ids.origin',
        'component_history_ids.product_id',
        'component_history_ids.product_id.default_code',
        'component_history_ids.product_id.name',
        'component_history_ids.product_id.product_tmpl_id.rms_component_label')
    def _compute_composition_summary(self):
        for lot in self:
            history = lot.component_history_ids
            inside = history.filtered(lambda c: c.kind == 'inside' and c.state == 'active')
            parts = [c._short_label() for c in inside]
            active_acc = history.filtered(lambda c: c.kind == 'accompanies' and c.state == 'active')
            for comp in history.filtered(lambda c: c.kind == 'accompanies'):
                if comp.state == 'active':
                    parts.append(_('con %s', comp._short_label()))
                elif (comp.state == 'unlinked' and comp.origin == 'factory'
                      and comp.product_id not in active_acc.product_id):
                    # Si ya se volvió a vincular, no se repite como «desvinculado».
                    parts.append(_('vino con %s (desvinculado)', comp._short_label()))
            lot.composition_summary = ' · '.join(parts) if parts else False
            lot.came_with_accessory = any(
                c.kind == 'accompanies' and c.origin == 'factory' for c in history)

    def _compute_mounted_in_lot_id(self):
        comps = self.env['rms.unit.component'].sudo().search([
            ('lot_id', 'in', self.ids), ('state', '=', 'active')])
        mapping = {c.lot_id.id: c.container_lot_id for c in comps}
        for lot in self:
            lot.mounted_in_lot_id = mapping.get(lot.id, False)

    def _compute_active_bundle_id(self):
        lines = self.env['rms.unit.bundle.line'].sudo().search([
            ('lot_id', 'in', self.ids), ('bundle_id.state', 'in', ACTIVE_BUNDLE_STATES)])
        mapping = {}
        for line in lines:
            mapping.setdefault(line.lot_id.id, self.env['rms.unit.bundle'].sudo())
            mapping[line.lot_id.id] |= line.bundle_id
        for lot in self:
            bundles = mapping.get(lot.id, self.env['rms.unit.bundle'])
            lot.active_bundle_ids = bundles
            reserved = bundles.filtered(lambda b: b.state == 'reserved')
            lot.active_bundle_id = (reserved or bundles)[:1]

    # ------------------------------------------------------------------
    # Bloqueo por unidad ofrecida
    # ------------------------------------------------------------------
    def _composition_lock_reason(self):
        """Texto con el presupuesto/paquete donde está ofrecida la unidad, o False."""
        self.ensure_one()
        # Gancho común de reservas (rms_sale_reservation): una reserva caducada o liberada ya no cuenta.
        Serial = self.env['sale.order.line.serial'].sudo()
        serials = Serial.search([('lot_id', '=', self.id)] + Serial._rms_holding_domain())
        if serials:
            orders = serials.sale_order_line_id.order_id
            return _('en el presupuesto %s', ', '.join(orders.mapped('name')))
        bundles = self.sudo().active_bundle_ids
        if bundles:
            return _('en el paquete %s', ', '.join(bundles.mapped('name')))
        return False

    def _check_composition_change_allowed(self):
        """Solo Dirección puede cambiar la composición de una unidad ofrecida."""
        self.ensure_one()
        reason = self._composition_lock_reason()
        if reason and not self.env['rms.director.helper'].is_manager():
            raise UserError(_(
                'Esta unidad está ofrecida %s. Pide a Dirección que apruebe el cambio.', reason))

    # ------------------------------------------------------------------
    # Acciones de la ficha
    # ------------------------------------------------------------------
    def action_open_components(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Piezas de %s', self.display_name),
            'res_model': 'rms.unit.component',
            'view_mode': 'list,form',
            'domain': [('container_lot_id', '=', self.id)],
            'context': {'default_container_lot_id': self.id, 'search_default_active': 1},
        }

    def action_open_add_component_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Añadir pieza'),
            'res_model': 'rms.unit.component.add.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_container_lot_id': self.id},
        }

    def action_open_mounted_in(self):
        self.ensure_one()
        return self.mounted_in_lot_id.get_formview_action()

    def action_open_bundle(self):
        self.ensure_one()
        if len(self.active_bundle_ids) == 1:
            return self.active_bundle_ids.get_formview_action()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Paquetes de %s', self.display_name),
            'res_model': 'rms.unit.bundle',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.active_bundle_ids.ids)],
        }
