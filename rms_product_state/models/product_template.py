from odoo import models, fields, api

DISCONTINUED_PARENT_CATEG = 'Descatalogado'
# Propiedades contables/de valoración de la categoría (dependen de la compañía): la categoría
# «Descatalogado / {MARCA}» recién creada las hereda de la categoría de la que sale el producto.
CATEG_COMPANY_PROPERTIES = (
    'property_account_income_categ_id', 'property_account_expense_categ_id',
    'property_stock_valuation_account_id', 'property_stock_journal',
    'property_price_difference_account_id', 'property_stock_account_production_cost_id',
    'property_valuation', 'property_cost_method',
)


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

    rms_prev_categ_id = fields.Many2one(
        'product.category', string='Categoría antes de descatalogar', copy=False, readonly=True,
        ondelete='set null',
        help="Categoría que tenía el producto antes de pasar a Descontinuado. Se restaura al volver "
             "a «En catálogo».",
    )

    # ------------------------------------------------------------------
    # Descontinuado => categoría «Descatalogado / {MARCA}»
    #
    # La marca es la categoría raíz del árbol de categorías de RMS (Marca / Familia). Los descuentos
    # de los descatalogados se configuran en LISTAS DE PRECIOS con reglas por esa categoría
    # (ver README): Odoo aplica una sola regla, así que sustituyen al de la familia sin acumularse.
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        templates._rms_sync_discontinued_categ()
        return templates

    def write(self, vals):
        if 'product_state_id' not in vals:
            return super().write(vals)
        before = {t.id: t.product_state_id.code for t in self}
        res = super().write(vals)
        for template in self:
            old, new = before[template.id], template.product_state_id.code
            if old != new:
                template._rms_sync_discontinued_categ()
        return res

    @api.model
    def _rms_discontinued_parent_categ(self):
        Categ = self.env['product.category'].sudo()
        parent = Categ.search([('name', '=', DISCONTINUED_PARENT_CATEG), ('parent_id', '=', False)], limit=1)
        return parent or Categ.create({'name': DISCONTINUED_PARENT_CATEG})

    @api.model
    def _rms_is_discontinued_categ(self, categ):
        parent = self.env['product.category'].sudo().search(
            [('name', '=', DISCONTINUED_PARENT_CATEG), ('parent_id', '=', False)], limit=1)
        return bool(parent) and categ.sudo().parent_path.startswith('%s/' % parent.id)

    @api.model
    def _rms_discontinued_categ_for(self, categ):
        """Categoría «Descatalogado / {MARCA}» de una categoría (se crea si no existe)."""
        Categ = self.env['product.category'].sudo()
        root = categ.sudo()
        while root.parent_id:
            root = root.parent_id
        parent = self._rms_discontinued_parent_categ()
        target = Categ.search([('parent_id', '=', parent.id), ('name', '=', root.name)], limit=1)
        if not target:
            target = Categ.create({'name': root.name, 'parent_id': parent.id})
            self._rms_copy_categ_properties(categ.sudo(), target)
        return target

    @api.model
    def _rms_copy_categ_properties(self, source, target):
        """Cuentas y valoración de la categoría nueva = las de la que deja el producto (por compañía)."""
        for company in self.env['res.company'].sudo().search([]):
            src = source.with_company(company)
            values = {name: src[name].id if src._fields[name].type == 'many2one' else src[name]
                      for name in CATEG_COMPANY_PROPERTIES if name in src._fields and src[name]}
            if values:
                target.with_company(company).write(values)

    def _rms_sync_discontinued_categ(self):
        """Descontinuado: pasa a «Descatalogado / {MARCA}» guardando la categoría anterior.
        Al volver a «En catálogo» la restaura."""
        for template in self.filtered(lambda t: t.categ_id):
            if template.product_state_id.code == 'discontinued':
                if self._rms_is_discontinued_categ(template.categ_id):
                    continue
                target = self._rms_discontinued_categ_for(template.categ_id)
                template.write({'rms_prev_categ_id': template.categ_id.id, 'categ_id': target.id})
            elif template.rms_prev_categ_id:
                if self._rms_is_discontinued_categ(template.categ_id):
                    template.categ_id = template.rms_prev_categ_id
                template.rms_prev_categ_id = False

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
