from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    rms_requested_state_id = fields.Many2one(
        'product.state', string='Estado pedido (el que sea)',
        domain="[('code', 'in', ('new', 'ex_demo', 'second_hand'))]",
        help="Para vender «el que sea» de un estado (Ex-Demo o 2ª mano) sin fijar "
             "el nº de serie: en el checklist de salida vale cualquier equipo de "
             "ese estado. Vacío = Nuevo. Si la línea tiene nº de serie elegidos, "
             "mandan los nº de serie.",
    )

    def _rms_reservable_state_codes(self):
        """«El que sea» de un estado pedido (Ex-Demo / 2ª mano) sin fijar la serie."""
        self.ensure_one()
        if self.rms_requested_state_id:
            return (self.rms_requested_state_id.code,)
        return super()._rms_reservable_state_codes()

    @api.depends('route_ids')
    def _compute_qty_to_invoice(self):
        """Líneas vendidas desde un depósito de cliente: se facturan según lo entregado (albarán DEP/VTA
        validado), aunque el producto esté en «según pedido»."""
        super()._compute_qty_to_invoice()
        for line in self:
            if (line.state == 'sale' and not line.display_type
                    and line.route_ids.filtered('rms_deposit_partner_id')):
                line.qty_to_invoice = line.qty_delivered - line.qty_invoiced
