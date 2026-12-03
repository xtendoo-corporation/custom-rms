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

    def rms_line_for_selector(self, index, product_id):
        """Resolve a client position only after checking the order is readable."""
        self.ensure_one()
        self.check_access('read')
        if type(index) is not int or index < 0 or type(product_id) is not int:
            return False
        lines = self.order_line.filtered(lambda line: not line.display_type and line.product_id)
        if (index >= len(lines) or lines[index].product_id.id != product_id
                or len(lines.filtered(lambda line: line.product_id.id == product_id)) != 1):
            return False
        return lines[index].id
