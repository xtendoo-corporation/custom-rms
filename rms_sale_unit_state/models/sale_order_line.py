import logging
import math

from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import str2bool

from .feature_flags import _rms_feature_enabled

_logger = logging.getLogger(__name__)

DISCOUNT_DEFAULTS = {'second_hand': 10.0, 'ex_demo': 0.0, 'discontinued': 0.0}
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


def _rms_is_discontinued_box(lot):
    return bool(lot and lot.product_id.product_tmpl_id.product_state_id.code == 'discontinued'
                and lot.product_state_id.code in (False, 'new'))


def _rms_effective_serial_state(serial):
    if _rms_is_discontinued_box(serial.lot_id):
        return 'discontinued'
    return serial.lot_id.product_state_id.code or 'new'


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

    def _rms_common_serial_state(self):
        self.ensure_one()
        states = {_rms_effective_serial_state(serial) for serial in self.serial_ids}
        if len(states) > 1:
            raise ValidationError('Todos los números de serie de la línea deben estar en el mismo estado.')
        return next(iter(states), False)

    @api.constrains('serial_ids', 'product_uom_qty')
    def _check_serial_ids_consistency(self):
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            return super()._check_serial_ids_consistency()
        for line in self:
            line._rms_common_serial_state()
        return super()._check_serial_ids_consistency()

    @api.depends('product_id', 'product_uom_id', 'product_uom_qty', 'serial_ids', 'serial_ids.price_unit')
    def _compute_price_unit(self):
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            return super()._compute_price_unit()
        for line in self:
            line._rms_common_serial_state()
        result = super()._compute_price_unit()
        for line in self.filtered(lambda l: l._rms_common_serial_state() == 'discontinued'):
            price = sum(line.serial_ids.mapped('price_unit')) / len(line.serial_ids)
            line.price_unit = price
            line.technical_price_unit = price
        return result

    def _sync_serial_state_discount(self):
        discontinued_active = _rms_feature_enabled(self.env, 'sell_discontinued')
        if discontinued_active:
            for line in self:
                line._rms_common_serial_state()
        result = super()._sync_serial_state_discount()
        active, discounts = _rms_unit_state_settings(self.env)
        if not active and not discontinued_active:
            return result
        if discontinued_active:
            discounts['discontinued'] = _rms_unit_state_percentages(
                self.env['ir.config_parameter'].sudo())['discontinued']
        for line in self.sudo().with_context(rms_syncing_serial_state_discount=True):
            if (discontinued_active and not line.serial_ids
                    and line.product_id.product_tmpl_id.product_state_id.code == 'discontinued'):
                # Al quitar la caja, la línea vuelve a como nace un Descontinuado sin caja
                # elegida (precio 0), con el precio técnico igual: no debe quedar como
                # «precio puesto a mano» con el importe de la tarifa.
                line.price_unit
                line.write({'price_unit': 0.0, 'technical_price_unit': 0.0})
                continue
            state = (line._rms_common_serial_state() if discontinued_active else
                     (line.serial_ids[0].product_state_id.code if line.serial_ids else False))
            if discontinued_active and state == 'discontinued':
                price = sum(line.serial_ids.mapped('price_unit')) / len(line.serial_ids)
                # Resolver primero cualquier recálculo pendiente del precio.
                line.price_unit
                line.write({'price_unit': price, 'technical_price_unit': price})
            elif not active or state not in ('second_hand', 'ex_demo'):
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
        discontinued_active = _rms_feature_enabled(self.env, 'sell_discontinued')
        if not active and not discontinued_active:
            return result
        if not self.env.context.get('rms_syncing_serial_state_discount'):
            lines = self.filtered('serial_ids')
            if not active:
                lines = lines.filtered(lambda line: line._rms_common_serial_state() == 'discontinued')
            if lines:
                lines.with_context(rms_syncing_serial_state_discount=True)._sync_serial_state_discount()
        return result

    @api.depends('product_id', 'product_uom_id', 'product_uom_qty')
    def _compute_discount(self):
        result = super()._compute_discount()
        active, _discounts = _rms_unit_state_settings(self.env)
        discontinued_active = _rms_feature_enabled(self.env, 'sell_discontinued')
        if not active and not discontinued_active:
            return result
        if not self.env.context.get('rms_syncing_serial_state_discount'):
            lines = self.filtered('serial_ids')
            if not active:
                lines = lines.filtered(lambda line: line._rms_common_serial_state() == 'discontinued')
            if lines:
                lines.with_context(rms_syncing_serial_state_discount=True)._sync_serial_state_discount()
        return result
