# -*- coding: utf-8 -*-

from odoo import fields, models


class SaleFichaUnlock(models.TransientModel):
    _name = 'rms.sale.ficha.unlock'
    _description = 'Autorizar pedido sin ficha completa'

    order_id = fields.Many2one('sale.order', string='Pedido', required=True, readonly=True)
    missing = fields.Text(related='order_id.rms_ficha_missing', string='Faltan')
    reason = fields.Text(string='Motivo', required=True)

    def action_apply(self):
        self.ensure_one()
        self.order_id._rms_ficha_unlock(self.reason)
        return {'type': 'ir.actions.act_window_close'}
