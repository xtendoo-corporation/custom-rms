from odoo import api, models
from odoo.exceptions import AccessError, UserError

from .feature_flags import _rms_feature_enabled


def _rms_salesperson_needs_boxes(env):
    """El bypass solo cubre comerciales internos sin ACL de lectura de lotes."""
    if not _rms_feature_enabled(env, 'salesperson_boxes') or env.su:
        return False
    if env.user.share or not env.user.has_group('sales_team.group_sale_salesman'):
        return False
    try:
        env['stock.lot'].check_access('read')
    except AccessError:
        return True
    return False


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().create(vals_list)
        self.check_access('create')
        vals_list = [dict(vals) for vals in vals_list]
        default_line = self.default_get(['sale_order_line_id']).get('sale_order_line_id')
        for vals in vals_list:
            if not vals.get('sale_order_line_id') and default_line:
                vals['sale_order_line_id'] = default_line
        lines = self.env['sale.order.line'].browse([v.get('sale_order_line_id') for v in vals_list if v.get('sale_order_line_id')])
        lines.check_access('write')
        for vals in vals_list:
            if vals.get('lot_id'):
                # Solo se lee el precio del lote elegido; nunca se acepta el precio del RPC.
                vals['price_unit'] = self.env['stock.lot'].sudo().browse(vals['lot_id']).custom_price
        # Odoo 19: sudo() quita del contexto los valores por defecto (default_*); se restauran.
        return super(SaleOrderLineSerial, self.sudo().with_context(self.env.context)).create(
            vals_list).with_env(self.env)

    def write(self, vals):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().write(vals)
        self.check_access('write')
        self.sale_order_line_id.check_access('write')
        if vals.get('sale_order_line_id'):
            self.env['sale.order.line'].browse(vals['sale_order_line_id']).check_access('write')
        for serial in self:
            lot_id = vals.get('lot_id') or serial.lot_id.id
            price = self.env['stock.lot'].sudo().browse(lot_id).custom_price
            super(SaleOrderLineSerial, serial.sudo()).write(dict(vals, price_unit=price))
        return True

    def unlink(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().unlink()
        self.check_access('unlink')
        self.sale_order_line_id.check_access('write')
        return super(SaleOrderLineSerial, self.sudo()).unlink()


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.constrains('serial_ids', 'product_uom_qty')
    def _check_serial_ids_consistency(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._check_serial_ids_consistency()
        self.check_access('write')
        return super(SaleOrderLine, self.sudo())._check_serial_ids_consistency()

    @api.constrains('product_id')
    def _check_serial_product(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._check_serial_product()
        self.check_access('write')
        return super(SaleOrderLine, self.sudo())._check_serial_product()

    def _rms_common_serial_state(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._rms_common_serial_state()
        self.check_access('read')
        return super(SaleOrderLine, self.sudo())._rms_common_serial_state()


class SaleOrderLineSerialSelectorWizard(models.TransientModel):
    _inherit = 'sale.order.line.serial.selector.wizard'

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().create(vals_list)
        self.check_access('create')
        default_line = self.default_get(['sale_order_line_id']).get('sale_order_line_id')
        vals_list = [dict(vals, sale_order_line_id=vals.get('sale_order_line_id') or default_line)
                     for vals in vals_list]
        for vals in vals_list:
            if not vals['sale_order_line_id']:
                raise AccessError('Se necesita una línea de venta accesible.')
            self.env['sale.order.line'].browse(vals['sale_order_line_id']).check_access('read')
        return super(SaleOrderLineSerialSelectorWizard, self.sudo().with_context(self.env.context)).create(
            vals_list).with_env(self.env)

    def write(self, vals):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().write(vals)
        self.check_access('write')
        self.mapped('sale_order_line_id').check_access('read')
        if 'sale_order_line_id' in vals:
            if not vals['sale_order_line_id']:
                raise AccessError('Se necesita una línea de venta accesible.')
            self.env['sale.order.line'].browse(vals['sale_order_line_id']).check_access('read')
        return super(SaleOrderLineSerialSelectorWizard, self.sudo()).write(vals)

    def web_read(self, specification):
        if not _rms_salesperson_needs_boxes(self.env) or 'lot_ids' not in specification:
            return super().web_read(specification)
        self.check_access('read')
        self.mapped('sale_order_line_id').check_access('read')
        ordinary = {key: value for key, value in specification.items() if key != 'lot_ids'}
        rows = super().web_read(ordinary)
        lots = super(SaleOrderLineSerialSelectorWizard, self.sudo()).web_read(
            {'lot_ids': specification['lot_ids']})
        by_id = {row['id']: row['lot_ids'] for row in lots}
        for row in rows:
            row['lot_ids'] = by_id[row['id']]
        return rows

    @api.model
    def default_get(self, fields_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().default_get(fields_list)
        line_id = self.env.context.get('default_sale_order_line_id')
        if line_id:
            self.env['sale.order.line'].browse(line_id).check_access('read')
        return super(SaleOrderLineSerialSelectorWizard, self.sudo().with_context(self.env.context)).default_get(
            fields_list)

    @api.depends('product_id', 'state_code', 'sale_order_line_id')
    def _compute_lot_candidates(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._compute_lot_candidates()
        self.mapped('sale_order_line_id').check_access('read')
        return super(SaleOrderLineSerialSelectorWizard, self.sudo())._compute_lot_candidates()

    def action_confirm(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().action_confirm()
        self.ensure_one()
        self.check_access('write')
        line = self.sale_order_line_id
        line.check_access('write')
        lot_ids = self.lot_ids.ids
        if not lot_ids:
            raise UserError('Selecciona al menos un número de serie.')
        line.serial_ids.unlink()
        line.product_uom_qty = len(lot_ids)
        self.env['sale.order.line.serial'].create([{
            'sale_order_line_id': line.id, 'lot_id': lot_id,
        } for lot_id in lot_ids])
        return {'type': 'ir.actions.act_window_close'}
