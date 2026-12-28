# -*- coding: utf-8 -*-
"""Entrada SAT agrupada (petición de Alonso, 28-12-2026).

Un cliente entrega muchos equipos a la vez (carros de MILO, MICA… o modelos
distintos): una sola referencia, un solo acuse y un solo resguardo. Por debajo
cada equipo sigue siendo una reparación propia, porque cada uno necesita su
fase, garantía, diagnóstico y presupuesto."""
from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from .repair_order import SAT_STAGES


class RepairBatch(models.Model):
    _name = 'rms.repair.batch'
    _description = 'Entrada SAT agrupada'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Referencia', required=True, copy=False, readonly=True, default='Nueva', index=True)
    company_id = fields.Many2one('res.company', string='Empresa', required=True, default=lambda self: self.env.company)
    partner_id = fields.Many2one('res.partner', string='Cliente', tracking=True, check_company=True)
    rms_contact_id = fields.Many2one('res.partner', string='Contacto', domain="[('id', 'child_of', partner_id)]")
    rms_site = fields.Selection([('madrid', 'Madrid'), ('sevilla', 'Sevilla')], string='Sede', required=True, tracking=True)
    rms_owner_type = fields.Selection([('customer', 'Del cliente'), ('company', 'Nuestro')],
                                      string='Propietario', required=True, default='customer')
    rms_entry_way = fields.Selection([('hand', 'En mano'), ('courier', 'Mensajería'), ('pickup', 'Recogida nuestra')],
                                     string='Cómo llega', required=True, default='hand')
    rms_tracking_ref = fields.Char(string='Nº de envío')
    date = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    rms_fault = fields.Text(string='Avería común', help='Se copia en cada equipo al añadirlo; luego se puede cambiar en cada uno.')
    rms_accessory_ids = fields.Many2many('rms.repair.accessory', string='Accesorios')
    note = fields.Text(string='Notas')
    user_id = fields.Many2one('res.users', string='Recibido por', default=lambda self: self.env.user, readonly=True)
    repair_ids = fields.One2many('repair.order', 'rms_batch_id', string='Equipos')
    repair_count = fields.Integer(string='Equipos', compute='_compute_counts')
    pending_entry_count = fields.Integer(string='Sin registrar la entrada', compute='_compute_counts')
    in_sat_count = fields.Integer(string='En el SAT', compute='_compute_counts')
    ready_count = fields.Integer(string='Listos para recoger', compute='_compute_counts')
    delivered_count = fields.Integer(string='Entregados', compute='_compute_counts')
    warranty_count = fields.Integer(string='En garantía', compute='_compute_counts')
    stage_summary = fields.Char(string='Por fase', compute='_compute_counts')
    photo_count = fields.Integer(string='Fotos', compute='_compute_photo_count')

    @api.depends('repair_ids.rms_in_sat', 'repair_ids.rms_stage', 'repair_ids.under_warranty', 'repair_ids.state')
    def _compute_counts(self):
        labels = dict(SAT_STAGES + [('cancel', 'Cancelado')])
        for batch in self:
            repairs = batch.repair_ids
            batch.repair_count = len(repairs)
            batch.pending_entry_count = len(repairs.filtered(
                lambda r: not r.rms_in_sat and r.state != 'cancel' and r.rms_stage not in ('delivered', 'cancel')))
            batch.in_sat_count = len(repairs.filtered('rms_in_sat'))
            batch.ready_count = len(repairs.filtered(lambda r: r.rms_stage == 'ready'))
            batch.delivered_count = len(repairs.filtered(lambda r: r.rms_stage == 'delivered'))
            batch.warranty_count = len(repairs.filtered('under_warranty'))
            counts = {}
            for repair in repairs:
                counts[repair.rms_stage] = counts.get(repair.rms_stage, 0) + 1
            batch.stage_summary = ' · '.join('%s: %s' % (labels.get(stage, stage), counts[stage])
                                             for stage, _label in SAT_STAGES + [('cancel', '')] if stage in counts)

    def _compute_photo_count(self):
        counts = dict(self.env['ir.attachment']._read_group(
            [('res_model', '=', self._name), ('res_id', 'in', self.ids),
             ('mimetype', '=like', 'image/%')], ['res_id'], ['__count'])) if self.ids else {}
        for batch in self:
            batch.photo_count = counts.get(batch.id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nueva') == 'Nueva':
                vals['name'] = self.env['ir.sequence'].next_by_code('rms.repair.batch') or 'Nueva'
        return super().create(vals_list)

    def write(self, vals):
        locked = {'partner_id', 'rms_owner_type', 'rms_site', 'company_id'} & set(vals)
        if locked and self.repair_ids.filtered('rms_in_sat'):
            raise UserError('Hay equipos del lote dentro del SAT: no se puede cambiar el cliente, '
                            'el propietario, la sede ni la empresa.')
        res = super().write(vals)
        # Lo común se mantiene en los equipos que aún no han entrado.
        common = {key: vals[key] for key in ('partner_id', 'rms_contact_id', 'rms_site', 'rms_owner_type',
                                             'rms_entry_way', 'rms_tracking_ref') if key in vals}
        if common:
            self.repair_ids.filtered(lambda r: not r.rms_in_sat and r.state == 'draft').write(common)
        return res

    def _rms_repair_vals(self, product, serial, lot):
        self.ensure_one()
        return {
            'rms_batch_id': self.id,
            'company_id': self.company_id.id,
            'partner_id': self.partner_id.id,
            'rms_contact_id': self.rms_contact_id.id,
            'rms_site': self.rms_site,
            'rms_owner_type': self.rms_owner_type,
            'rms_entry_way': self.rms_entry_way,
            'rms_tracking_ref': self.rms_tracking_ref,
            'rms_fault': self.rms_fault,
            'rms_accessory_ids': [Command.set(self.rms_accessory_ids.ids)],
            'product_id': product.id,
            'product_uom': product.uom_id.id,
            'lot_id': lot.id if lot else False,
            'rms_serial_in': False if lot else serial,
        }

    def action_add_equipment(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Añadir equipos', 'res_model': 'rms.repair.batch.add.wizard',
                'view_mode': 'form', 'target': 'new', 'context': {'default_batch_id': self.id}}

    def action_register_entry(self):
        """Registra la entrada de todos los equipos pendientes y manda UN acuse."""
        for batch in self:
            pending = batch.repair_ids.filtered(lambda r: not r.rms_in_sat and r.state == 'draft')
            if not pending:
                raise UserError('No hay equipos pendientes de registrar en %s.' % batch.name)
            pending.with_context(rms_batch_receipt=True).action_rms_register_entry()
            batch._rms_send_receipt(pending)
        return True

    def _rms_send_receipt(self, repairs):
        self.ensure_one()
        if self.rms_owner_type != 'customer' or self.rms_entry_way not in ('courier', 'pickup'):
            return
        email = self.rms_contact_id.email or self.partner_id.email
        if not email:
            self.message_post(body='No se ha enviado el acuse de recibo: falta el correo del contacto y del cliente.')
            return
        template = self.env.ref('rms_repair_sat.mail_template_sat_batch_receipt')
        template.send_mail(self.id, force_send=False, email_values={'email_to': email})

    def action_print_receipt(self):
        return self.env.ref('rms_repair_sat.action_report_batch_receipt').report_action(self)

    def action_open_repairs(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('rms_repair_sat.action_rms_sat_repairs')
        action.update({'domain': [('rms_batch_id', '=', self.id)], 'context': {'default_rms_batch_id': self.id},
                       'name': self.name})
        return action

    def _rms_receipt_terms(self):
        return self.env['repair.order']._rms_receipt_terms()

    def _rms_receipt_repairs(self):
        self.ensure_one()
        return self.repair_ids.filtered(lambda r: r.state != 'cancel').sorted(lambda r: (r.product_id.display_name or '', r.lot_id.name or r.rms_serial_in or ''))


class RepairOrderBatch(models.Model):
    _inherit = 'repair.order'

    rms_batch_id = fields.Many2one('rms.repair.batch', string='Entrada agrupada', index=True, copy=False,
                                   ondelete='restrict', tracking=True)
    rms_quote_amount = fields.Monetary(string='Presupuesto (base)', currency_field='rms_currency_id',
                                       compute='_compute_rms_quote_amount')

    def _compute_rms_quote_amount(self):
        for repair in self:
            order = repair.sudo().sale_order_id
            repair.rms_quote_amount = order.amount_untaxed if order and order.state != 'cancel' else 0.0

    def _compute_rms_photo_count(self):
        # Las fotos del conjunto, adjuntas a la entrada agrupada, valen para cada equipo.
        super()._compute_rms_photo_count()
        batches = self.mapped('rms_batch_id')
        if not batches:
            return
        counts = dict(self.env['ir.attachment']._read_group(
            [('res_model', '=', 'rms.repair.batch'), ('res_id', 'in', batches.ids),
             ('mimetype', '=like', 'image/%')], ['res_id'], ['__count']))
        for repair in self.filtered('rms_batch_id'):
            repair.rms_photo_count += counts.get(repair.rms_batch_id.id, 0)


class ResPartnerRepairBatch(models.Model):
    _inherit = 'res.partner'

    rms_repair_batch_count = fields.Integer(string='Entradas SAT agrupadas', compute='_compute_rms_repair_batch_count')

    def _compute_rms_repair_batch_count(self):
        Batch = self.env['rms.repair.batch']
        allowed = Batch.has_access('read')
        for partner in self:
            partner.rms_repair_batch_count = Batch.search_count(
                [('partner_id', 'child_of', partner.commercial_partner_id.id)]) if allowed and partner.id else 0

    def action_rms_open_repair_batches(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Entradas SAT agrupadas', 'res_model': 'rms.repair.batch',
                'view_mode': 'list,form', 'domain': [('partner_id', 'child_of', self.commercial_partner_id.id)],
                'context': {'default_partner_id': self.commercial_partner_id.id}}
