# -*- coding: utf-8 -*-
"""Preparar en bloque los productos de Odoo a partir de los artículos de Sage
(caso 3: el checklist necesita que cada nº de serie de Sage tenga producto y
que ese producto se siga por nº de serie)."""
from collections import defaultdict
import re

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.sage_library import article_parts
from ..models.scan_rule import normalize_code


class SageProductPrepare(models.TransientModel):
    _name = 'rms.sage.product.prepare'
    _description = 'Preparar productos desde Sage'

    line_ids = fields.Many2many('rms.sage.stock.line', string='Líneas de Sage')
    preview = fields.Text(compute='_compute_preview', string='Qué se va a hacer')

    @api.model
    def _groups(self, lines):
        """Agrupa las líneas sin producto por modelo (referencia sin el prefijo
        de estado D-/2M-): las variantes Demo y 2ª mano son el mismo producto."""
        groups = defaultdict(lambda: self.env['rms.sage.stock.line'])
        for line in lines.filtered(lambda l: l.is_current and not l.product_id):
            key = normalize_code(line.model_code or line.article_code)
            if key:
                groups[key] |= line
        return groups

    @api.model
    def _existing_product(self, model):
        Product = self.env['product.template']
        return Product.search([('default_code', '=ilike', model)], limit=2)

    @api.depends('line_ids')
    def _compute_preview(self):
        for wizard in self:
            groups = wizard._groups(wizard.line_ids)
            create = assign = ambiguous = 0
            for key, lines in groups.items():
                found = wizard._existing_product(lines[0].model_code or lines[0].article_code)
                if len(found) == 1:
                    assign += 1
                elif found:
                    ambiguous += 1
                else:
                    create += 1
            tracked = wizard._products_to_track(wizard.line_ids)
            wizard.preview = (
                "Artículos de Sage sin producto: %d\n"
                "  - se crearán como productos nuevos: %d\n"
                "  - se asignarán a un producto que ya tiene esa referencia: %d\n"
                "  - con varias coincidencias (se dejan para asignar a mano): %d\n"
                "Productos que en Sage tienen nº de serie y en Odoo no se siguen por nº de serie: %d"
                % (len(groups), create, assign, ambiguous, len(tracked))
            )

    def action_create_products(self):
        """Crea (o asigna) un producto por cada modelo de Sage sin producto y
        deja apuntada la correspondencia para que las próximas cargas lo
        reconozcan solas."""
        self.ensure_one()
        self.env['product.template'].check_access('create')
        Map = self.env['rms.sage.article.map']
        existing_maps = set(Map.search([]).mapped('article_code'))
        created = assigned = skipped = 0
        resolved = self.env['rms.sage.stock.line']
        unknown_brand = False
        groups = self._groups(self.line_ids)
        Article = self.env['rms.sage.article'].sudo()
        all_codes = set()
        for lines in groups.values():
            all_codes.update(filter(None, lines.mapped('model_code') + lines.mapped('article_code')))
        master_brands = Article._brands_by_article(all_codes)
        master_names = {article.code_normalized: article.name for article in Article.search(
            [('code_normalized', 'in', [normalize_code(code) for code in all_codes])]) if article.name}
        for key, lines in groups.items():
            model = (lines[0].model_code or lines[0].article_code).strip()
            # Primero los enlaces ya hechos (fusiones, alias): la demo o la 2ª
            # mano de un modelo enlazado no debe crear otro producto.
            linked = Map.search([('article_code', 'in', [normalize_code(model)] + [
                normalize_code(c) for c in lines.mapped('article_code')])]).product_tmpl_id.filtered('active')
            found = linked[:1] if len(linked) == 1 else self._existing_product(model)
            if len(found) > 1:
                skipped += 1
                continue
            template = found
            if not template:
                # La marca del maestro de Sage manda; si no está, la de la carga.
                codes = [normalize_code(model)] + [normalize_code(c) for c in lines.mapped('article_code')]
                brand_id = next((master_brands[c] for c in codes if c in master_brands), False)
                brand = self.env['product.category'].browse(brand_id) if brand_id else lines.brand_categ_id[:1]
                if not brand:
                    if not unknown_brand:
                        unknown_brand = self._unknown_brand()
                    brand = unknown_brand
                has_serials = any(line.serial_normalized and line.quantity == 1 for line in lines)
                name = (next((master_names[c] for c in codes if c in master_names), False)
                        or next((line.article_name for line in lines if line.article_name), False) or model)
                template = self.env['product.template'].create(
                    self._new_template_vals(model, name, brand, has_serials))
                created += 1
            else:
                assigned += 1
            for article in set(lines.mapped('article_code')):
                code = normalize_code(article)
                if code and code not in existing_maps:
                    Map.create({'article_code': code, 'product_tmpl_id': template.id})
                    existing_maps.add(code)
            resolved |= self.env['rms.sage.stock.line'].search(
                [('article_normalized', 'in', [normalize_code(a) for a in set(lines.mapped('article_code'))])])
        if resolved:
            resolved._resolve_products()
            refresh = getattr(self.env['rms.stock.count.scan'], '_refresh_sage_suggestions', None)
            if refresh:
                refresh(resolved.filtered('is_current').mapped('serial_normalized'))
        return self._notify(
            "Productos desde Sage",
            "Creados: %d · Asignados a uno existente: %d · Con varias coincidencias (a mano): %d"
            % (created, assigned, skipped))

    # ------------------------------------------------------------------
    # Piezas comunes con "Crear este producto" del escáner del recuento
    # ------------------------------------------------------------------

    @api.model
    def _unknown_brand(self):
        Category = self.env['product.category']
        return (Category.search([('name', '=', 'Sin marca'), ('parent_id', '=', False)], limit=1)
                or Category.create({'name': 'Sin marca'}))

    @api.model
    def _new_template_vals(self, model, name, brand, tracked):
        """Producto nuevo a partir de un artículo de Sage: referencia sin el
        prefijo de marca, categoría de marca de primer nivel, almacenable y
        con nº de serie si en Sage lo lleva."""
        return {
            'name': name, 'default_code': model, 'categ_id': brand.id,
            'type': 'consu', 'is_storable': True,
            'tracking': 'serial' if tracked else 'none',
            'company_id': False,
        }

    @api.model
    def _article_template(self, article, model=None):
        """Producto que ya corresponde a un artículo del maestro de Sage:
        primero los enlaces hechos (alias), después la referencia. Mira
        también los archivados para no crear nunca un duplicado.
        {'model', 'template', 'status': missing | exists | archived | ambiguous}"""
        model = (model or article_parts(self.env, article.code)[0]).strip()
        codes = list({normalize_code(model), normalize_code(article.code)} - {''})
        Template = self.env['product.template'].sudo().with_context(active_test=False)
        found = self.env['rms.sage.article.map'].sudo().search(
            [('article_code', 'in', codes)]).with_context(active_test=False).product_tmpl_id
        if not found:
            found = Template.search([('default_code', '=ilike', model)], limit=3)
        active = found.filtered('active')
        if len(active) == 1:
            return {'model': model, 'template': active, 'status': 'exists'}
        if active:
            return {'model': model, 'template': Template.browse(), 'status': 'ambiguous'}
        if found:
            return {'model': model, 'template': found[:1], 'status': 'archived'}
        return {'model': model, 'template': Template.browse(), 'status': 'missing'}

    @api.model
    def _create_from_article(self, article, by_quantity=False, reference=None, name=None):
        """Crea el producto de un artículo del maestro de Sage que no tiene
        existencias (no hay líneas de las que partir), igual que
        action_create_products: nombre y marca del maestro, alias apuntado y
        líneas de Sage de ese artículo enlazadas. Quien llama comprueba el
        permiso; aquí se crea con sudo()."""
        info = self._article_template(article)
        if info['status'] != 'missing':
            return info['template']
        model = info['model']
        sudo = self.sudo()
        brand_id = self.env['rms.sage.article'].sudo()._brands_by_article([article.code]).get(
            article.code_normalized)
        brand = self.env['product.category'].sudo().browse(brand_id) if brand_id else sudo._unknown_brand()
        template = self.env['product.template'].sudo().create(
            dict(self._new_template_vals(reference or model, name or article.name or model, brand, not by_quantity),
                 product_state_id=self.env.ref('rms_product_state.state_discontinued').id))
        Map = self.env['rms.sage.article.map'].sudo()
        code = normalize_code(article.code)
        if code and not Map.search_count([('article_code', '=', code)], limit=1):
            Map.create({'article_code': code, 'product_tmpl_id': template.id})
        # La identidad es el código completo sin la marca de estado, no el
        # modelo sin prefijo de marca: dos marcas pueden compartir modelo.
        def base_code(value):
            value = (value or '').strip()
            value = re.sub(r'^(?:D-|2M-|DEMO-)', '', value, flags=re.IGNORECASE)
            value = re.sub(r'[-. ]DEMO$', '', value, flags=re.IGNORECASE)
            return normalize_code(value)

        base = base_code(article.code)
        Article = self.env['rms.sage.article'].sudo()
        related_articles = Article.search([]).filtered(lambda a: base_code(a.code) == base)
        brands = Article._brands_by_article(related_articles.mapped('code'))
        codes = {code}
        if brand_id:
            codes.update(a.code_normalized for a in related_articles
                         if brands.get(a.code_normalized) == brand_id)
        # La tabla tiene cientos de miles de filas de histórico: primero se
        # obtienen solo los códigos de artículo distintos (consulta agrupada),
        # se filtran en Python y después se buscan las líneas de esos códigos.
        Line = self.env['rms.sage.stock.line'].sudo()
        Line.flush_model(['article_code', 'article_normalized', 'brand_categ_id'])
        if brand_id:
            self.env.cr.execute(
                "SELECT DISTINCT article_code, article_normalized FROM rms_sage_stock_line "
                "WHERE brand_categ_id = %s", (brand_id,))
        else:
            self.env.cr.execute(
                "SELECT DISTINCT article_code, article_normalized FROM rms_sage_stock_line "
                "WHERE article_normalized = %s", (code,))
        matching = {
            normalized for article_code, normalized in self.env.cr.fetchall()
            if normalized and base_code(article_code) == base
            and (not brands.get(normalized) or brands[normalized] == brand_id)}
        if matching:
            line_domain = [('article_normalized', 'in', sorted(matching))]
            if brand_id:
                line_domain.append(('brand_categ_id', '=', brand_id))
            lines = Line.search(line_domain)
        else:
            lines = Line.browse()
        codes.update(lines.mapped('article_normalized'))
        for related_code in codes - {False, ''}:
            if not Map.search_count([('article_code', '=', related_code)], limit=1):
                Map.create({'article_code': related_code, 'product_tmpl_id': template.id})
        if lines:
            lines._resolve_products()
            self.env['rms.stock.count.scan'].sudo()._refresh_sage_suggestions(
                lines.filtered('is_current').mapped('serial_normalized'))
        return template.with_env(self.env)

    @api.model
    def _products_to_track(self, lines):
        """Productos de las líneas que en Sage llevan nº de serie unitario y en
        Odoo no se siguen por nº de serie."""
        serial_lines = lines.filtered(
            lambda l: l.is_current and l.product_id and l.serial_normalized and l.quantity == 1)
        return serial_lines.product_id.product_tmpl_id.filtered(lambda t: t.tracking != 'serial')

    def action_enable_serial_tracking(self):
        """Activa almacenable + seguimiento por nº de serie. Se salta los
        productos que ya tienen existencias sin nº de serie en Odoo (cambiar
        el seguimiento con stock dejaría cantidades sin nº de serie)."""
        self.ensure_one()
        templates = self._products_to_track(self.line_ids)
        if not templates:
            raise UserError("No hay productos que activar en las líneas elegidas.")
        quants = self.env['stock.quant'].sudo().search([
            ('product_id.product_tmpl_id', 'in', templates.ids), ('quantity', '!=', 0),
            ('location_id.usage', '=', 'internal')])
        with_stock = quants.product_id.product_tmpl_id
        todo = templates - with_stock
        if todo:
            todo.write({'is_storable': True, 'tracking': 'serial'})
        message = "Activado el seguimiento por nº de serie en %d productos." % len(todo)
        if with_stock:
            message += " No se han tocado %d con existencias en Odoo: %s" % (
                len(with_stock), ", ".join(with_stock[:10].mapped('display_name')))
        return self._notify("Seguimiento por nº de serie", message)

    def _notify(self, title, message):
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': title, 'message': message, 'sticky': True, 'type': 'success',
                           'next': {'type': 'ir.actions.act_window_close'}}}


class SageStockLine(models.Model):
    _inherit = 'rms.sage.stock.line'

    def action_prepare_products(self):
        """Abre el asistente con las líneas seleccionadas (o todas las vigentes
        sin producto si no se ha elegido ninguna)."""
        lines = self or self.search([('is_current', '=', True), ('match_state', '!=', 'ok')])
        return {
            'type': 'ir.actions.act_window', 'name': 'Preparar productos desde Sage',
            'res_model': 'rms.sage.product.prepare', 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
            'context': {'default_line_ids': [(6, 0, lines.ids)]},
        }


class SageProductCreateWizard(models.TransientModel):
    _name = 'rms.sage.product.create.wizard'
    _description = 'Dar de alta un producto de Sage'

    article_id = fields.Many2one('rms.sage.article', string='Artículo', required=True, readonly=True)
    request_id = fields.Many2one('rms.sage.product.request', readonly=True)
    operator_id = fields.Many2one('rms.stock.count.operator', readonly=True)
    reference = fields.Char(string='Referencia', required=True)
    name = fields.Char(string='Nombre', required=True)
    brand_id = fields.Many2one('product.category', string='Marca', readonly=True)
    tracking_choice = fields.Selection([('serial', 'Con nº de serie'), ('none', 'Por cantidad')], string='Seguimiento')
    twin_ids = fields.Many2many('product.template', compute='_compute_twins', string='Posibles gemelos')
    twin_line_ids = fields.One2many('rms.sage.product.create.twin', 'wizard_id', string='Posibles gemelos')

    @api.model
    def _values_for_article(self, article):
        model = self.env['rms.sage.product.prepare']._article_template(article)['model']
        brand_id = self.env['rms.sage.article'].sudo()._brands_by_article([article.code]).get(article.code_normalized)
        brand = self.env['product.category'].sudo().browse(brand_id)
        while brand.parent_id:
            brand = brand.parent_id
        mask = brand.rms_ref_mask or ''
        if model.isdigit() and mask.count('#') == len(model):
            digits = iter(model)
            model = ''.join(next(digits) if c == '#' else c for c in mask)
        return {'reference': model, 'name': article.name or model, 'brand_id': brand.id or False}

    @api.model
    def default_get(self, names):
        vals = super().default_get(names)
        article = self.env['rms.sage.article'].sudo().browse(vals.get('article_id') or self.env.context.get('default_article_id')).exists()
        if article:
            vals.update({k: v for k, v in self._values_for_article(article).items() if k in names})
        return vals

    @api.depends('article_id', 'brand_id', 'reference')
    def _compute_twins(self):
        for wizard in self:
            article = wizard.article_id
            references = set()
            if article:
                model = self.env['rms.sage.product.prepare']._article_template(article)['model']
                references = {normalize_code(value) for value in (article.code, wizard.reference, model)} - {''}
            article_code = normalize_code(article.code or '')
            # Trozos del CÓDIGO de Sage (no de la descripción): «A20-HH-TX» → A20, HH, TX.
            code_tokens = {t for t in re.findall(r'[A-Z0-9]+', (article.code or '').upper()) if len(t) >= 2}
            article_label = normalize_code((article.name or '').split(' - ', 1)[0])
            if len(article_label) < 3:
                article_label = ''
            candidates = self.env['product.template'].sudo().search([
                ('active', '=', True), ('categ_id', 'child_of', wizard.brand_id.id),
            ]) if wizard.brand_id and article else self.env['product.template']
            matches = []
            for product in candidates:
                root = product.categ_id
                while root.parent_id:
                    root = root.parent_id
                if root != wizard.brand_id:
                    continue
                product_code = normalize_code(product.default_code or '')
                product_label = normalize_code((product.name or '').split(' - ', 1)[0])
                if len(product_label) < 3:
                    product_label = ''
                if product_code and product_code in references:
                    matches.append((0, product.id))
                elif ((article_label and article_label in (product_label, product_code))
                      or (product_label and article_code and product_label == article_code)):
                    matches.append((1, product.id))
                elif len(code_tokens & set(re.findall(
                        r'[A-Z0-9]+', ((product.name or '') + ' ' + (product.default_code or '')).upper()))) >= 2:
                    # Mismo modelo escrito de otra forma: comparte dos trozos del código.
                    matches.append((2, product.id))
            wizard.twin_ids = [fields.Command.set([pid for _, pid in sorted(matches)[:5]])]

    def _check_reviewer(self):
        if not self.env['rms.stock.count.operator']._can_create_products():
            raise UserError('Solo los revisores de productos pueden resolver esta solicitud.')

    def _link_product(self, template):
        self.ensure_one()
        code = normalize_code(self.article_id.code)
        mapping = self.env['rms.sage.article.map'].sudo().search([('article_code', '=', code)], limit=1)
        if mapping and mapping.product_tmpl_id != template:
            raise UserError('Este artículo de Sage ya está enlazado a otro producto.')
        if not mapping:
            self.env['rms.sage.article.map'].sudo().create({'article_code': code, 'product_tmpl_id': template.id})
        lines = self.env['rms.sage.stock.line'].sudo().search([('article_normalized', '=', code)])
        lines._resolve_products()
        if self.request_id:
            self.request_id._resolve_product(template)
        if self.operator_id:
            self.operator_id.current_product_id = template.product_variant_id
        return template

    @api.model_create_multi
    def create(self, vals_list):
        wizards = super().create(vals_list)
        for wizard in wizards:
            wizard.twin_line_ids = [fields.Command.create({'product_tmpl_id': product.id}) for product in wizard.twin_ids]
        return wizards

    def action_use_twin(self):
        self.ensure_one()
        self._check_reviewer()
        template = self.env['product.template'].browse(self.env.context.get('twin_id')).exists()
        if not template or template not in self.twin_ids:
            raise UserError('Elige uno de los posibles gemelos.')
        self._link_product(template)
        return {'type': 'ir.actions.act_window_close'}

    def action_create(self):
        self.ensure_one()
        self._check_reviewer()
        if not self.tracking_choice:
            raise UserError('Elige el seguimiento del producto.')
        key = normalize_code(self.reference)
        if not key:
            raise UserError('Indica una referencia válida.')
        products = self.env['product.product'].sudo().search([
            ('active', '=', True), ('rms_default_code_normalized', '=', key)], limit=1)
        if products:
            raise UserError('Ya existe un producto activo con esta referencia.')
        prepare = self.env['rms.sage.product.prepare']
        if prepare._article_template(self.article_id)['status'] != 'missing':
            raise UserError('Este artículo ya tiene producto o presenta varias coincidencias.')
        template = prepare._create_from_article(self.article_id, by_quantity=self.tracking_choice == 'none', reference=self.reference, name=self.name)
        self._link_product(template)
        request = self.request_id
        operator = self.operator_id
        self.env['rms.sage.scanner.product'].sudo().create({
            'product_tmpl_id': template.id, 'article_code': self.article_id.code, 'article_name': self.article_id.name,
            'session_id': (request.session_id or operator.session_id).id, 'operator_name': request.operator_name or operator.name,
            'user_id': self.env.user.id, 'by_quantity': self.tracking_choice == 'none'})
        return {'type': 'ir.actions.act_window_close'}


class ProductCategory(models.Model):
    _inherit = 'product.category'

    rms_ref_mask = fields.Char(string='Máscara de referencia')

    @api.model
    def _seed_meyer_ref_mask(self):
        brand = self.search([('name', '=', 'Meyer Sound'), ('parent_id', '=', False)], limit=1)
        if brand and not brand.rms_ref_mask:
            brand.rms_ref_mask = '##.###.###.##'


class SageProductCreateTwin(models.TransientModel):
    _name = 'rms.sage.product.create.twin'
    _description = 'Posible gemelo de un producto de Sage'

    wizard_id = fields.Many2one('rms.sage.product.create.wizard', required=True, ondelete='cascade')
    product_tmpl_id = fields.Many2one('product.template', string='Producto', required=True, readonly=True)

    def action_use_twin(self):
        self.ensure_one()
        return self.wizard_id.with_context(twin_id=self.product_tmpl_id.id).action_use_twin()
