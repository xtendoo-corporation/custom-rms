from odoo import fields, models


class StockRoute(models.Model):
    _inherit = 'stock.route'

    rms_deposit = fields.Boolean(
        string='Ruta de depósito de cliente', copy=False,
        help="Ruta creada por «Alta de depósito de cliente»: la línea del pedido que la use se factura "
             "según lo entregado (albarán «Venta desde depósito» validado).")
    rms_deposit_partner_id = fields.Many2one('res.partner', string='Cliente del depósito', copy=False)
    rms_deposit_location_id = fields.Many2one('stock.location', string='Ubicación del cliente', copy=False)
