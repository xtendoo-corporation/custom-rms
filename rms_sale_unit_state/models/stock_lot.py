from odoo import api, fields, models

from .feature_flags import _rms_feature_enabled


class StockLot(models.Model):
    _inherit = 'stock.lot'

    rms_show_unit_price = fields.Boolean(compute='_compute_rms_show_unit_price')

    @api.depends('product_id', 'product_id.product_tmpl_id.product_state_id')
    def _compute_rms_show_unit_price(self):
        enabled = _rms_feature_enabled(self.env, 'sell_discontinued')
        for lot in self:
            lot.rms_show_unit_price = enabled and lot.product_id.product_tmpl_id.product_state_id.code == 'discontinued'
