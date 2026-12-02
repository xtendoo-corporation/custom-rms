from odoo import api, models
from odoo.exceptions import ValidationError

from .feature_flags import _rms_feature_enabled
from .sale_order_line import _rms_is_discontinued_box


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    def _check_state_allowed(self):
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            return super()._check_state_allowed()
        other = self.filtered(lambda rec: not _rms_is_discontinued_box(rec.lot_id))
        return super(SaleOrderLineSerial, other)._check_state_allowed()

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            return super().create(vals_list)
        records = super().create(vals_list)
        for rec in records:
            if _rms_is_discontinued_box(rec.lot_id) and (not rec.lot_id.custom_price or not rec.price_unit):
                raise ValidationError('Pon el precio de esta caja antes de presupuestarla')
        return records
