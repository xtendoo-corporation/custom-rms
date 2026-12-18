from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    rms_fully_delivered = fields.Boolean(
        string='Entregada del todo', compute='_compute_rms_fully_delivered', store=True,
        help='Una serie de una línea entregada del todo deja de contar como apartada.')

    @api.depends('qty_delivered', 'product_uom_qty')
    def _compute_rms_fully_delivered(self):
        for line in self:
            line.rms_fully_delivered = line.product_uom_qty > 0 and line.qty_delivered >= line.product_uom_qty

    @api.model
    def _rms_committed_lines(self, lines):
        """Límite de Descatalogado: una línea con series de un presupuesto cuya reserva ya se liberó
        deja de comprometer stock."""
        lines = super()._rms_committed_lines(lines)
        released = lines.filtered(
            lambda l: l.serial_ids and l.order_id.state in ('draft', 'sent')
            and l.order_id.rms_reservation_state in ('none', 'expired'))
        return lines - released
