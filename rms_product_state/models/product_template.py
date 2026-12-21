from odoo import models, fields, api


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    product_state_id = fields.Many2one(
        'product.state',
        string='Estado en catálogo',
        default=lambda self: self._default_product_state_id(),
        domain="[('code', 'in', ('new', 'discontinued'))]",
        help="En catálogo o Descontinuado. No archiva el producto ni cambia el "
             "precio; un Descontinuado solo se puede presupuestar hasta el stock disponible."
    )
    rms_recommend_archive = fields.Boolean(
        string='Recomendar archivar', compute='_compute_rms_recommend_archive',
        search='_search_rms_recommend_archive',
        help="Producto Descontinuado sin ningún nº de serie ni en inventario ni "
             "en depósito. Lo archiva una persona.",
    )

    # Sin uso desde 19.0.1.4.0 (Descontinuado ya no cambia la categoría). Se mantiene para que las bases que
    # aún tienen la vista de 19.0.1.3.0 (que lo nombra) sigan abriendo la ficha hasta actualizarse.
    rms_prev_categ_id = fields.Many2one(
        'product.category', string='Categoría antes de descatalogar', copy=False, readonly=True,
        ondelete='set null')

    @api.model
    def _default_product_state_id(self):
        return self.env['product.state'].search([('code', '=', 'new')], limit=1)

    def _rms_products_with_stock_serials(self, product_ids):
        """Variantes con existencias: alguna serie en ubicación interna o de depósito, o (sin seguimiento
        por serie) cantidad en ubicación interna o de tránsito. Lo entregado a un cliente de un producto sin
        serie no cuenta: no hay nada que devolver."""
        Quant = self.env['stock.quant'].sudo()
        quants = Quant._read_group([
            ('product_id', 'in', product_ids), ('lot_id', '!=', False),
            ('quantity', '>', 0),
            ('location_id.usage', 'in', ('internal', 'transit', 'customer')),
        ], ['product_id'], [])
        plain = Quant._read_group([
            ('product_id', 'in', product_ids), ('lot_id', '=', False),
            ('product_id.tracking', '!=', 'serial'),
            ('quantity', '>', 0),
            ('location_id.usage', 'in', ('internal', 'transit')),
        ], ['product_id'], [])
        return {product.id for product, in quants} | {product.id for product, in plain}

    @api.depends('product_state_id', 'product_variant_ids')
    def _compute_rms_recommend_archive(self):
        disc = self.filtered(lambda t: t.product_state_id.code == 'discontinued' and t.active)
        (self - disc).rms_recommend_archive = False
        if not disc:
            return
        busy = self._rms_products_with_stock_serials(disc.product_variant_ids.ids)
        for tmpl in disc:
            tmpl.rms_recommend_archive = not (set(tmpl.product_variant_ids.ids) & busy)

    def _search_rms_recommend_archive(self, operator, value):
        self.flush_model(['product_state_id', 'active'])
        candidates = self.search([('product_state_id.code', '=', 'discontinued')])
        flagged = candidates.filtered('rms_recommend_archive')
        if isinstance(value, (list, tuple, set)):
            value = True in value
        positive = (operator in ('=', 'in')) == bool(value)
        return [('id', 'in' if positive else 'not in', flagged.ids)]
