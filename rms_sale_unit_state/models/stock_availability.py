from collections import defaultdict

from odoo import api, models
from odoo.exceptions import ValidationError

from .feature_flags import _rms_feature_enabled


def _lots_in_stock(env, lots, company):
    """Existencias físicas netas por lote en ubicaciones internas de la empresa."""
    if not lots or not company:
        return set()
    quants = env['stock.quant'].sudo().search([
        ('lot_id', 'in', lots.ids),
        ('location_id.usage', '=', 'internal'),
        ('location_id.company_id', '=', company.id),
    ])
    quantities = defaultdict(float)
    for quant in quants:
        quantities[quant.lot_id.id] += quant.quantity
    return {lot_id for lot_id, qty in quantities.items() if qty > 0}


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    def _rms_check_stock(self):
        for rec in self:
            if rec.lot_id.id not in _lots_in_stock(
                self.env, rec.lot_id, rec.sale_order_line_id.order_id.company_id
            ):
                raise ValidationError('Este equipo no está en el inventario: no se puede presupuestar')

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_feature_enabled(self.env, 'only_in_stock'):
            return super().create(vals_list)
        records = super().create(vals_list)
        records._rms_check_stock()
        return records

    def write(self, vals):
        if not _rms_feature_enabled(self.env, 'only_in_stock'):
            return super().write(vals)
        result = super().write(vals)
        self._rms_check_stock()
        return result


class SaleOrderLineSerialSelectorWizard(models.TransientModel):
    _inherit = 'sale.order.line.serial.selector.wizard'

    @api.depends('product_id', 'state_code', 'sale_order_line_id')
    def _compute_lot_candidates(self):
        if not _rms_feature_enabled(self.env, 'only_in_stock'):
            return super()._compute_lot_candidates()
        result = super()._compute_lot_candidates()
        for wizard in self:
            candidates = wizard.lot_candidates or []
            lots = self.env['stock.lot'].browse([item['id'] for item in candidates])
            available = _lots_in_stock(self.env, lots, wizard.sale_order_line_id.order_id.company_id)
            wizard.lot_candidates = [item for item in candidates if item['id'] in available]
        return result
