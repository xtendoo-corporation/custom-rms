from odoo import models

from .sale_order_line import _rms_unit_state_settings


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_update_prices(self):
        result = super().action_update_prices()
        active, _discounts = _rms_unit_state_settings(self.env)
        if active:
            self._get_update_prices_lines().filtered('serial_ids')._sync_serial_state_discount()
        return result
