import logging

from odoo import api, models

from .feature_flags import _rms_feature_enabled

_logger = logging.getLogger(__name__)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _rms_archive_protection_sets(self):
        """Devuelve las variantes con movimientos y las que impiden archivar."""
        variants = self.with_context(active_test=False).mapped('product_variant_ids')
        ids = variants.ids
        if not ids:
            return set(), set()

        moves = self.env['stock.move']._read_group(
            [('product_id', 'in', ids), ('state', '=', 'done')], ['product_id'], [])
        moved = {product.id for product, in moves}

        # Deben contar también las reservas de otros comerciales.
        reservations = self.env['sale.order.line.serial'].sudo()._read_group([
            ('lot_id.product_id', 'in', ids),
            ('sale_order_line_id.order_id.state', '!=', 'cancel'),
        ], ['lot_id'], [])
        lots = self.env['stock.lot'].browse([lot.id for lot, in reservations if lot])
        protected = set(lots.mapped('product_id').ids) & set(ids)

        if 'rms.stock.count.scan' in self.env:
            scans = self.env['rms.stock.count.scan']._read_group([
                '|', ('product_id', 'in', ids), ('lot_id.product_id', 'in', ids),
                ('ignored', '=', False), ('session_id.state', 'not in', ('cancel', 'done')),
            ], ['product_id', 'lot_id'], [])
            protected.update(product.id for product, lot in scans if product and product.id in ids)
            scan_lots = self.env['stock.lot'].browse([lot.id for product, lot in scans if lot])
            protected.update(set(scan_lots.mapped('product_id').ids) & set(ids))

        if 'rms.sage.stock.line' in self.env:
            sage = self.env['rms.sage.stock.line']._read_group([
                ('product_id', 'in', ids), ('is_current', '=', True), ('quantity', '>', 0),
            ], ['product_id'], [])
            protected.update(product.id for product, in sage if product)
        return moved, protected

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
            moved, protected = products._rms_archive_protection_sets()
            # El cálculo de existencias debe hacerse para todo el lote, no por ficha.
            products.mapped('qty_available')
            for product in products:
                try:
                    with self.env.cr.savepoint():
                        if product.qty_available > 0:
                            continue
                        variants = set(product.with_context(active_test=False).product_variant_ids.ids)
                        if not variants.intersection(moved):
                            continue
                        if variants.intersection(protected):
                            continue
                        product.active = False
                        product.message_post(
                            body="Este producto ha sido archivado automáticamente porque su estado es 'Descontinuado' y su stock está liquidado (0 unidades)."
                        )
                except Exception:
                    _logger.exception('No se pudo archivar el producto %s', product.id)
