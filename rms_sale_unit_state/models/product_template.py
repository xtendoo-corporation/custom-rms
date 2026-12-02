import logging

from odoo import api, models

from .feature_flags import _rms_feature_enabled

_logger = logging.getLogger(__name__)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model
    def _cron_archive_discontinued_products(self):
        if not _rms_feature_enabled(self.env, 'safe_archive'):
            return super()._cron_archive_discontinued_products()

        discontinued_state = self.env['product.state'].search([('code', '=', 'discontinued')], limit=1)
        if not discontinued_state:
            return

        last_id = 0
        while True:
            products = self.search([
                ('product_state_id', '=', discontinued_state.id),
                ('active', '=', True),
                ('id', '>', last_id),
            ], order='id', limit=100)
            if not products:
                break
            last_id = products[-1].id
            for product in products:
                try:
                    with self.env.cr.savepoint():
                        if product.qty_available > 0:
                            continue
                        variants = product.with_context(active_test=False).product_variant_ids.ids
                        if not self.env['stock.move'].sudo().search_count([
                            ('product_id', 'in', variants), ('state', '=', 'done'),
                        ], limit=1):
                            continue
                        if self.env['sale.order.line.serial'].sudo().search_count([
                            ('lot_id.product_id', 'in', variants),
                            ('sale_order_line_id.order_id.state', '!=', 'cancel'),
                        ], limit=1):
                            continue
                        if 'rms.stock.count.scan' in self.env and self.env['rms.stock.count.scan'].sudo().search_count([
                            '|', ('product_id', 'in', variants), ('lot_id.product_id', 'in', variants),
                            ('ignored', '=', False), ('session_id.state', 'not in', ('cancel', 'done')),
                        ], limit=1):
                            continue
                        if 'rms.sage.stock.line' in self.env and self.env['rms.sage.stock.line'].sudo().search_count([
                            ('product_id', 'in', variants), ('is_current', '=', True), ('quantity', '>', 0),
                        ], limit=1):
                            continue
                        product.active = False
                        product.message_post(
                            body="Este producto ha sido archivado automáticamente porque su estado es 'Descontinuado' y su stock está liquidado (0 unidades)."
                        )
                except Exception:
                    _logger.exception('No se pudo archivar el producto %s', product.id)
