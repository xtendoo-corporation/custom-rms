from odoo import models, fields, api
from odoo.exceptions import ValidationError

class StockLot(models.Model):
    _inherit = 'stock.lot'

    product_state_id = fields.Many2one(
        'product.state',
        string='Estado',
        default=lambda self: self._default_product_state_id(),
        required=True,
        domain="[('code', '!=', 'discontinued')]",
        help="Estado de la unidad: Nuevo, Demo, 2ª Mano o Ex-Demo. «Descontinuado» es del producto, no de la unidad."
    )
    custom_price = fields.Float(
        string='Precio Custom (Ex-Demo/2ª Mano)',
        digits='Product Price',
        help="Precio NETO FINAL de esta unidad en el presupuesto (sin descuento de estado). "
             "Obligatorio (> 0) para presupuestar o vender unidades 2ª Mano / Ex-Demo."
    )
    product_state_code = fields.Char(
        related='product_state_id.code',
        string='Código de Estado',
        store=True
    )


    state_history_ids = fields.One2many(
        'stock.lot.state.history', 'lot_id', string='Historial de estado', readonly=True)
    rms_days_in_demo = fields.Integer(
        string='Días en Demo', compute='_compute_rms_days_in_demo',
        help="Días que lleva la unidad en estado Demo (desde el último cambio a Demo; "
             "0 si no está en Demo). Para las reglas internas que dependen de ese plazo.")

    @api.depends('product_state_id', 'state_history_ids.date', 'state_history_ids.to_state_id')
    def _compute_rms_days_in_demo(self):
        now = fields.Datetime.now()
        for lot in self:
            if lot.product_state_code != 'demo':
                lot.rms_days_in_demo = 0
                continue
            changes = lot.state_history_ids.filtered(lambda h: h.to_state_id.code == 'demo')
            since = max(changes.mapped('date')) if changes else lot.create_date
            lot.rms_days_in_demo = max((now - since).days, 0) if since else 0

    def write(self, vals):
        if 'product_state_id' not in vals:
            return super().write(vals)
        before = {lot.id: lot.product_state_id for lot in self}
        res = super().write(vals)
        history = [{'lot_id': lot.id, 'from_state_id': before[lot.id].id,
                    'to_state_id': lot.product_state_id.id}
                   for lot in self if before[lot.id] != lot.product_state_id]
        if history:
            self.env['stock.lot.state.history'].sudo().create(
                [dict(vals_, user_id=self.env.uid) for vals_ in history])
            self._rms_sync_open_move_lines()
        return res

    def _rms_sync_open_move_lines(self):
        """El estado se copia a la línea de movimiento al reservar/escanear y de ahí vuelve al nº de serie
        al validar (``stock.move.line._action_done``). Un cambio hecho en la ficha de la serie con la línea
        aún sin hacer debe llegar a esa línea; si no, la validación lo pisaría con el valor obsoleto."""
        lines = self.env['stock.move.line'].sudo().search([
            ('lot_id', 'in', self.ids), ('state', 'not in', ('done', 'cancel'))])
        for line in lines:
            if line.product_state_id != line.lot_id.product_state_id:
                line.product_state_id = line.lot_id.product_state_id
        return lines

    def _rms_check_sale_price(self):
        """2ª Mano y Ex-Demo se venden al precio del lote (precio neto final, sin descuento de estado):
        sin precio no se presupuestan ni se venden."""
        for lot in self:
            if lot.product_state_code in ('second_hand', 'ex_demo') and lot.custom_price <= 0:
                raise ValidationError(
                    f"La caja {lot.name} ({lot.product_state_id.name}) no tiene precio: "
                    "ponle precio en su ficha antes de presupuestarla.")

    @api.model
    def _default_product_state_id(self):
        return self.env['product.state'].search([('code', '=', 'new')], limit=1)

    @api.onchange('product_id')
    def _onchange_product_id_set_state(self):
        if self.product_id and self.product_id.product_tmpl_id.product_state_id:
            self.product_state_id = self.product_id.product_tmpl_id.product_state_id

    @api.constrains('product_state_id')
    def _check_state_not_discontinued(self):
        if self.filtered(lambda lot: lot.product_state_id.code == 'discontinued'):
            raise ValidationError(
                'Descontinuado es un estado del producto, no de la unidad. '
                'Elige Nuevo, Demo, 2ª Mano o Ex-Demo.')
