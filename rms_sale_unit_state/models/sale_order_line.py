from odoo import models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _sync_serial_state_discount(self):
        result = super()._sync_serial_state_discount()
        params = self.env['ir.config_parameter'].sudo()
        if params.get_param('rms_sale_unit_state.custom_discounts', 'False') not in ('True', '1'):
            return result

        discounts = {
            'second_hand': float(params.get_param('rms_sale_unit_state.second_hand_discount', '10.0')),
            'ex_demo': float(params.get_param('rms_sale_unit_state.ex_demo_discount', '0.0')),
        }
        # Escritura interna de valores calculados, igual que en el módulo base.
        for line in self.sudo():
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
