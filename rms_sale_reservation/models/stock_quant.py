from odoo import api, fields, models


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    # El Many2one «Apartado en» da AccessError a un comercial ante el presupuesto de otro: estos campos
    # (texto, calculados en sudo desde la serie) son los que se ven en pantalla.
    rms_reserved_order_name = fields.Char(string='Presupuesto apartado', compute='_compute_rms_reserved_info')
    rms_reserved_deadline = fields.Datetime(string='Hasta', compute='_compute_rms_reserved_info')

    @api.depends('lot_id')
    def _compute_rms_reserved_info(self):
        Serial = self.env['sale.order.line.serial'].sudo()
        serials = Serial.search([('lot_id', 'in', self.lot_id.ids)] + Serial._rms_holding_domain()) \
            if self.lot_id else Serial
        by_lot = {s.lot_id.id: s for s in serials}
        for quant in self:
            serial = by_lot.get(quant.lot_id.id)
            quant.rms_reserved_order_name = serial.rms_order_name if serial else False
            quant.rms_reserved_deadline = serial.rms_deadline if serial and serial.rms_status != 'confirmed' else False
