from odoo import models

from .sale_order_line import _rms_unit_state_settings, _rms_is_discontinued_box
from .feature_flags import _rms_feature_enabled


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_update_prices(self):
        result = super().action_update_prices()
        active, _discounts = _rms_unit_state_settings(self.env)
        if active or _rms_feature_enabled(self.env, 'sell_discontinued'):
            lines = self._get_update_prices_lines().filtered('serial_ids')
            if not active:
                lines = lines.filtered(lambda line: all(
                    _rms_is_discontinued_box(serial.lot_id) for serial in line.serial_ids))
            lines._sync_serial_state_discount()
        return result
