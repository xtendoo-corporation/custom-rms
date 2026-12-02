# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import AccessError, UserError
from psycopg2 import IntegrityError

from .scan_rule import normalize_code


class SageProductRequest(models.Model):
    _name = 'rms.sage.product.request'
    _description = 'Solicitud de alta de producto Sage'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'article_name'
    _order = 'id desc'

    article_id = fields.Many2one('rms.sage.article', ondelete='set null', index=True)
    article_code = fields.Char(string='Código Sage')
    article_name = fields.Char(string='Artículo')
    note = fields.Text(string='Nota del operario')
    session_id = fields.Many2one('rms.stock.count.session', string='Recuento', required=True)
    operator_name = fields.Char(string='Operario')
    user_id = fields.Many2one('res.users', string='Solicitante')
    scan_ids = fields.One2many('rms.stock.count.scan', 'product_request_id', string='Lecturas')
    state = fields.Selection([('pending', 'Pendiente'), ('done', 'Resuelta'), ('rejected', 'Rechazada')],
                             default='pending', required=True, tracking=True, index=True)
    product_tmpl_id = fields.Many2one('product.template', string='Producto')
    rejection_reason = fields.Text(string='Motivo del rechazo')

    def init(self):
        self.env.cr.execute("""CREATE UNIQUE INDEX IF NOT EXISTS rms_sage_product_request_pending_article
            ON rms_sage_product_request (article_id) WHERE state = 'pending' AND article_id IS NOT NULL""")

    def _check_reviewer(self):
        if not self.env.user.has_group('rms_stock_count_session.group_product_reviewer'):
            raise UserError('Solo los revisores de productos pueden resolver solicitudes.')

    def _schedule_reviewers(self):
        activity_type = self.env.ref('mail.mail_activity_data_todo')
        group = self.env.ref('rms_stock_count_session.group_product_reviewer')
        for request in self:
            for user in group.sudo().user_ids.filtered('active'):
                existing = self.env['mail.activity'].sudo().search_count([
                    ('res_model', '=', self._name), ('res_id', '=', request.id),
                    ('activity_type_id', '=', activity_type.id), ('user_id', '=', user.id)])
                if not existing:
                    request.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                        summary='Revisar solicitud de alta de producto')

    def _close_activities(self):
        for request in self:
            activities = self.env['mail.activity'].sudo().search([
                ('res_model', '=', self._name), ('res_id', '=', request.id)])
            activities.action_feedback(feedback='Solicitud resuelta')

    def _resolve_product(self, template):
        self.ensure_one()
        self._check_reviewer()
        if self.state != 'pending':
            raise UserError('Esta solicitud ya está resuelta.')
        product = template.product_variant_id
        if not product:
            raise UserError('El producto no tiene una variante.')
        if self.article_id:
            code = normalize_code(self.article_id.code)
            Map = self.env['rms.sage.article.map'].sudo()
            mapping = Map.search([('article_code', '=', code)], limit=1)
            if mapping and mapping.product_tmpl_id != template:
                raise UserError('Este artículo de Sage ya está enlazado a otro producto.')
            if not mapping:
                Map.create({'article_code': code, 'product_tmpl_id': template.id})
            lines = self.env['rms.sage.stock.line'].sudo().search([('article_normalized', '=', code)])
            lines._resolve_products()
        scans = self.scan_ids.filtered(lambda s: s.scan_type == 'unknown' and not s.product_id).sorted('id')
        closed = scans.filtered(lambda s: s.session_id.state not in ('counting', 'review'))
        for session in closed.mapped('session_id'):
            count = len(closed.filtered(lambda s: s.session_id == session))
            self.message_post(body='%s lectura(s) del recuento %s quedaron sin asignar porque ya está cerrado.' % (count, session.display_name))
        assigned_serials = set()
        for scan in scans - closed:
            if product.tracking != 'none' and scan.serial_normalized and scan.serial_normalized in assigned_serials:
                scan.message = '%s con nº de serie %s ya está leído: borra esta lectura repetida.' % (product.display_name, scan.lot_name or scan.code)
                continue
            try:
                scan._check_assignment_duplicate(product)
            except UserError as error:
                scan.message = str(error)
                continue
            scan.product_id = product
            scan.action_assign_product()
            if product.tracking != 'none' and scan.serial_normalized:
                assigned_serials.add(scan.serial_normalized)
        self.write({'state': 'done', 'product_tmpl_id': template.id})
        self._close_activities()
        return True

    def action_create_product(self):
        self.ensure_one()
        self._check_reviewer()
        if self.state != 'pending' or not self.article_id:
            raise UserError('La solicitud debe estar pendiente y tener un artículo de Sage.')
        return {'type': 'ir.actions.act_window', 'name': 'Dar de alta',
                'res_model': 'rms.sage.product.create.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_article_id': self.article_id.id, 'default_request_id': self.id}}

    def action_use_product(self):
        self.ensure_one()
        self._check_reviewer()
        if not self.product_tmpl_id:
            raise UserError('Elige el producto existente.')
        self._resolve_product(self.product_tmpl_id)
        return True

    def action_reject(self):
        self.ensure_one()
        self._check_reviewer()
        if self.state != 'pending':
            raise UserError('Esta solicitud ya está resuelta.')
        if not (self.rejection_reason or '').strip():
            raise UserError('Indica el motivo del rechazo.')
        self.state = 'rejected'
        self._close_activities()
        return True


class StockCountOperator(models.Model):
    _inherit = 'rms.stock.count.operator'

    current_product_request_id = fields.Many2one('rms.sage.product.request', string='Alta pendiente actual')

    def write(self, vals):
        if vals.get('current_product_id'):
            vals = dict(vals, current_product_request_id=False)
        return super().write(vals)

    def scanner_catalog_request(self, article_id=False, note=False, scan_id=False):
        self.ensure_one()
        if self.env.user.share:
            raise AccessError("Los usuarios compartidos no pueden solicitar altas de productos.")
        self._check_counting()
        article = self.env['rms.sage.article'].sudo().browse(article_id or []).exists()
        note = (note or '').strip()
        if not article and not note:
            raise UserError('Describe el producto para pedir el alta.')
        Request = self.env['rms.sage.product.request'].sudo()
        # Serializa las peticiones del mismo artículo antes de buscar/crear.
        if article:
            self.env.cr.execute('SELECT id FROM rms_sage_article WHERE id = %s FOR UPDATE', [article.id])
        request = Request.search([('article_id', '=', article.id), ('state', '=', 'pending')], limit=1) if article else Request.browse()
        if not request:
            try:
                with self.env.cr.savepoint():
                    request = Request.create({'article_id': article.id, 'article_code': article.code or '',
                        'article_name': article.name or note, 'note': note, 'session_id': self.session_id.id,
                        'operator_name': self.name, 'user_id': self.env.user.id})
            except IntegrityError as error:
                if not article or error.diag.constraint_name != 'rms_sage_product_request_pending_article':
                    raise
                request = Request.search([('article_id', '=', article.id), ('state', '=', 'pending')], limit=1)
                if not request:
                    raise
        self.write({'current_product_id': False, 'current_product_request_id': request.id})
        domain = [('operator_id', '=', self.id), ('session_id', '=', self.session_id.id),
                  ('scan_type', '=', 'unknown'), ('product_id', '=', False),
                  ('product_request_id', '=', False), ('ignored', '=', False)]
        if scan_id:
            domain.append(('id', '=', scan_id))
        scan = self.env['rms.stock.count.scan'].search(domain, order='id desc', limit=1)
        if scan:
            scan.write({'product_request_id': request.id, 'message': request._pending_message()})
        request._schedule_reviewers()
        return {'status': 'requested', 'message': 'Avisado a Dirección: el producto se dará de alta pronto. ¡Puedes seguir contando!', 'state': self._scanner_state()}


class StockCountScan(models.Model):
    _inherit = 'rms.stock.count.scan'

    product_request_id = fields.Many2one('rms.sage.product.request', string='Solicitud de alta', ondelete='set null')


class SageProductRequestMessage(models.Model):
    _inherit = 'rms.sage.product.request'

    def _pending_message(self):
        self.ensure_one()
        return 'Pendiente de alta: %s' % ' '.join(filter(None, [self.article_code, self.article_name]))
