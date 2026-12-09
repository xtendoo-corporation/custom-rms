from odoo import api, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.depends('route_ids')
    def _compute_qty_to_invoice(self):
        """Política «según entregado» para las líneas vendidas desde un depósito de cliente: no se factura
        hasta que el albarán DEP/VTA está validado, aunque el producto esté en «según pedido»."""
        super()._compute_qty_to_invoice()
        for line in self:
            if (line.state == 'sale' and not line.display_type
                    and any(route.rms_deposit for route in line.route_ids)):
                line.qty_to_invoice = line.qty_delivered - line.qty_invoiced
