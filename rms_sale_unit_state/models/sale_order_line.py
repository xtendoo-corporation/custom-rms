import logging
import math

from odoo import api, models
from odoo.tools.misc import str2bool

_logger = logging.getLogger(__name__)

DISCOUNT_DEFAULTS = {'second_hand': 10.0, 'ex_demo': 0.0}
PARAM_PREFIX = 'rms_sale_unit_state.'


def _rms_unit_state_percentages(params):
    discounts = {}
    for state, default in DISCOUNT_DEFAULTS.items():
        raw = params.get_param(PARAM_PREFIX + state + '_discount', str(default))
        try:
            value = float(str(raw).replace(',', '.'))
            if not math.isfinite(value) or not 0.0 <= value <= 100.0:
                raise ValueError('porcentaje fuera de rango')
        except (ValueError, TypeError, OverflowError):
            _logger.warning('Descuento de %s inválido (%r); se usa %s', state, raw, default)
            value = default
        discounts[state] = value
    return discounts


def _rms_unit_state_settings(env):
    params = env['ir.config_parameter'].sudo()
    raw = params.get_param(PARAM_PREFIX + 'custom_discounts', 'False')
    try:
        active = str2bool(raw, default=False)
    except (ValueError, TypeError, AttributeError):
        active = False
    if not active:
        return False, {}
    return True, _rms_unit_state_percentages(params)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _sync_serial_state_discount(self):
        result = super()._sync_serial_state_discount()
        active, discounts = _rms_unit_state_settings(self.env)
        if not active:
            return result
        for line in self.sudo().with_context(rms_syncing_serial_state_discount=True):
            state = line.serial_ids[0].product_state_id.code if line.serial_ids else False
            if state not in discounts:
                continue
            pct = discounts[state]
            if 'discount1' in line._fields:
                line.discount1, line.discount2, line.discount3 = pct, 0.0, 0.0
                line.discount = line._get_final_discount() if hasattr(line, '_get_final_discount') else pct
            else:
                line.discount = pct
        return result

    @api.depends('product_id', 'product_uom_id', 'product_uom_qty')
    def _compute_discount1(self):
        result = super()._compute_discount1()
        active, _discounts = _rms_unit_state_settings(self.env)
        if active and not self.env.context.get('rms_syncing_serial_state_discount'):
            self.filtered('serial_ids').with_context(
                rms_syncing_serial_state_discount=True
            )._sync_serial_state_discount()
        return result

    @api.depends('product_id', 'product_uom_id', 'product_uom_qty')
    def _compute_discount(self):
        result = super()._compute_discount()
        active, _discounts = _rms_unit_state_settings(self.env)
        if active and not self.env.context.get('rms_syncing_serial_state_discount'):
            self.filtered('serial_ids').with_context(
                rms_syncing_serial_state_discount=True
            )._sync_serial_state_discount()
        return result
