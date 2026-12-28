from odoo import models

LINE_FIELDS_TO_RECOMPUTE = (
    "qty_to_invoice",
    "untaxed_amount_to_invoice",
    "invoice_status",
)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _rms_recompute_invoicing(self):
        """Recalcula lo pendiente de facturar tras cambiar la política de productos.

        Odoo no recalcula los pedidos confirmados cuando cambia la política de
        facturación de un producto (a propósito, para no alterar pedidos
        cerrados). Este método lo fuerza en los pedidos indicados: cantidad e
        importe a facturar y estado de facturación de cada línea y del pedido.
        """
        lines = self.order_line
        for field_name in LINE_FIELDS_TO_RECOMPUTE:
            self.env.add_to_compute(lines._fields[field_name], lines)
        lines.flush_recordset(list(LINE_FIELDS_TO_RECOMPUTE))
        self.env.add_to_compute(self._fields["invoice_status"], self)
        self.flush_recordset(["invoice_status"])
