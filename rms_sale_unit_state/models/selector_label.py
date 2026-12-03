from odoo import api, fields, models

from .sale_order_line import _rms_is_discontinued_box


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    rms_serial_label = fields.Char(compute='_compute_rms_serial_label')
    rms_serial_title = fields.Char(compute='_compute_rms_serial_label')

    @api.depends('serial_ids', 'serial_ids.lot_id', 'serial_ids.lot_id.name',
                 'serial_ids.lot_id.product_state_id', 'product_id.product_tmpl_id.product_state_id')
    def _compute_rms_serial_label(self):
        for line in self:
            line.check_access('read')
            # Solo se leen con privilegios las series de esta línea accesible.
            serials = line.sudo().serial_ids
            names = serials.lot_id.mapped('name')
            if not serials:
                line.rms_serial_label = 'Nuevo'
                line.rms_serial_title = False
                continue
            state = ('Descontinuado' if all(_rms_is_discontinued_box(s.lot_id) for s in serials)
                     else serials[0].product_state_id.name)
            line.rms_serial_label = f"{state} · {names[0]}" if len(names) == 1 else f"{state} · {len(names)} cajas"
            line.rms_serial_title = ', '.join(names)
