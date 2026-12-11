from odoo import fields, models, _


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rms_bundle_ids = fields.One2many(
        'rms.unit.bundle', 'sale_order_id', string='Paquetes de 2ª mano')

    def _action_cancel(self):
        res = super()._action_cancel()
        self.sudo().rms_bundle_ids._release_from_order(_('presupuesto cancelado'))
        return res

    def _action_confirm(self):
        res = super()._action_confirm()
        self.sudo().rms_bundle_ids._mark_sold()
        return res

    def unlink(self):
        bundles = self.sudo().rms_bundle_ids
        res = super().unlink()
        bundles._release_from_order(_('presupuesto eliminado'))
        return res


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    rms_bundle_id = fields.Many2one(
        'rms.unit.bundle', string='Paquete de 2ª mano', copy=False, ondelete='set null', index='btree_not_null')

    def unlink(self):
        bundles = self.sudo().rms_bundle_id
        res = super().unlink()
        bundles._release_from_order(_('se han borrado líneas del paquete del presupuesto'))
        return res
