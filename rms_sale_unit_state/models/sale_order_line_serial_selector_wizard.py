from odoo import api, fields, models
from odoo.exceptions import UserError

from .feature_flags import _rms_feature_enabled
from .sale_order_line import _rms_is_discontinued_box


class SaleOrderLineSerialSelectorWizard(models.TransientModel):
    _inherit = 'sale.order.line.serial.selector.wizard'

    state_code = fields.Selection(selection='_selection_state_code')

    @api.model
    def _selection_state_code(self):
        options = [('second_hand', '2ª Mano'), ('ex_demo', 'Ex-Demo')]
        if _rms_feature_enabled(self.env, 'sell_discontinued'):
            options.append(('discontinued', 'Descontinuado (caja nueva)'))
        return options

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        result = super().fields_get(allfields, attributes)
        state = result.get('state_code')
        if state and 'selection' in state:
            # El cliente no envía las claves default_* al cargar la vista: la acción que abre
            # el selector marca expresamente si el producto es Descontinuado. Sin marca, no se filtra.
            if self.env.context.get('rms_selector_discontinued_product') is False:
                state['selection'] = [item for item in state['selection'] if item[0] != 'discontinued']
        return result

    @api.constrains('state_code', 'sale_order_line_id')
    def _check_discontinued_product(self):
        for wizard in self:
            if wizard.state_code == 'discontinued' and (
                not _rms_feature_enabled(self.env, 'sell_discontinued')
                or wizard.product_id.product_tmpl_id.product_state_id.code != 'discontinued'
            ):
                raise UserError('El estado Descontinuado solo está disponible para productos descontinuados con la venta habilitada.')

    @api.model
    def default_get(self, fields_list):
        result = super().default_get(fields_list)
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            # Una línea que conserva cajas de Descontinuado con la venta apagada no debe
            # proponer un estado que el selector no ofrece.
            if result.get('state_code') not in (None, False, 'second_hand', 'ex_demo'):
                result.pop('state_code')
            return result
        line = self.env['sale.order.line'].browse(result.get('sale_order_line_id'))
        if line and (
            (line.serial_ids and all(_rms_is_discontinued_box(s.lot_id) for s in line.serial_ids))
            or (not line.serial_ids and line.product_id.product_tmpl_id.product_state_id.code == 'discontinued')
        ):
            result['state_code'] = 'discontinued'
        return result

    @api.depends('product_id', 'state_code', 'sale_order_line_id')
    def _compute_lot_candidates(self):
        if not _rms_feature_enabled(self.env, 'sell_discontinued'):
            return super()._compute_lot_candidates()
        others = self.filtered(lambda w: w.state_code != 'discontinued')
        result = super(SaleOrderLineSerialSelectorWizard, others)._compute_lot_candidates()
        for wiz in self - others:
            lots = self.env['stock.lot']
            if wiz.product_id.product_tmpl_id.product_state_id.code == 'discontinued':
                lots = lots.search([
                    ('product_id', '=', wiz.product_id.id),
                    '|', ('product_state_code', '=', 'new'), ('product_state_id', '=', False),
                ])
            reservations = self.env['sale.order.line.serial'].sudo().search([
                ('lot_id', 'in', lots.ids),
                ('sale_order_line_id.order_id.state', '!=', 'cancel'),
                ('sale_order_line_id', '!=', wiz.sale_order_line_id.id),
            ])
            reserved_by = {s.lot_id.id: s.sale_order_line_id.order_id.user_id.name or 'un comercial'
                           for s in reservations}
            wiz.lot_candidates = [{
                'id': lot.id, 'name': lot.name,
                'location': lot.location_id.display_name or '',
                'reserved_by': reserved_by.get(lot.id),
            } for lot in lots]
        return result
