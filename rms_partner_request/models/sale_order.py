# -*- coding: utf-8 -*-

from markupsafe import Markup, escape

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

GROUP_MANAGER = 'rms_partner_request.group_partner_request_manager'
# Clientes de antes del alta por solicitud: se pide completar la ficha como
# mucho una vez cada tantos días («si no se ha hecho recientemente»).
FICHA_REMINDER_DAYS = 90


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rms_ficha_missing = fields.Text(
        string='Faltan en la ficha del cliente', compute='_compute_rms_ficha_missing')
    rms_ficha_strict = fields.Boolean(
        string='Ficha completa obligatoria', compute='_compute_rms_ficha_missing')
    rms_ficha_unlock_reason = fields.Text(
        string='Motivo de la autorización sin ficha completa', readonly=True, copy=False, tracking=True)
    rms_ficha_unlock_user_id = fields.Many2one(
        'res.users', string='Autorizado sin ficha completa por', readonly=True, copy=False)

    @api.depends('partner_id', 'partner_shipping_id', 'partner_invoice_id')
    def _compute_rms_ficha_missing(self):
        for order in self:
            if not order.partner_id:
                order.rms_ficha_missing = False
                order.rms_ficha_strict = False
                continue
            missing = order.partner_id._rms_ficha_missing(
                shipping=order.partner_shipping_id, invoice=order.partner_invoice_id)
            order.rms_ficha_missing = '\n'.join(missing) or False
            order.rms_ficha_strict = order.partner_id.sudo().commercial_partner_id.rms_strict_ficha

    def action_confirm(self):
        # El código del sistema (firma en el portal, procesos automáticos) no
        # se para aquí: el control es para quien confirma desde Odoo.
        if not self.env.su:
            blocked = self.filtered(
                lambda order: order.rms_ficha_strict and order.rms_ficha_missing
                and not order.rms_ficha_unlock_user_id)
            if blocked:
                order = blocked[0]
                raise UserError(
                    'No se puede confirmar el pedido %s: a la ficha del cliente le faltan datos.\n- %s\n\n'
                    'Pide la actualización con «Pedir actualización de datos» o, si es urgente, que '
                    'Administración autorice este pedido.' % (order.name, order.rms_ficha_missing.replace('\n', '\n- '))
                )
        res = super().action_confirm()
        for order in self.filtered(lambda order: order.rms_ficha_missing and not order.rms_ficha_strict):
            order._rms_schedule_ficha_update()
        return res

    def _rms_schedule_ficha_update(self):
        """Cliente de antes del alta por solicitud con la ficha incompleta: no
        se bloquea, pero el comercial tiene que aprovechar el pedido para
        completar sus datos."""
        self.ensure_one()
        # sudo: res.partner - fecha del último aviso, la pone el sistema
        partner = self.partner_id.sudo().commercial_partner_id
        today = fields.Date.context_today(self)
        last = partner.rms_ficha_reminder_date
        if last and last > today - timedelta(days=FICHA_REMINDER_DAYS):
            return
        partner.rms_ficha_reminder_date = today
        user = self.user_id or self.env.user
        note = escape('Faltan en la ficha del cliente:') + Markup('<ul>%s</ul>') % Markup('').join(
            Markup('<li>%s</li>') % line for line in self.rms_ficha_missing.split('\n'))
        note += escape('Pídeselos al cliente y envía una solicitud «Actualizar datos».')
        # sudo: mail.activity - aviso al comercial del pedido
        self.sudo().activity_schedule(
            'mail.mail_activity_data_todo', user_id=user.id,
            summary='Completar la ficha del cliente', note=note,
        )

    def action_rms_request_update(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Actualizar datos del cliente',
            'res_model': 'rms.partner.request',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_request_type': 'update',
                'default_parent_id': self.partner_id.commercial_partner_id.id,
                'default_country_id': False,
                'default_notes': 'Pedido %s. Faltan: %s' % (
                    self.name, (self.rms_ficha_missing or '').replace('\n', ', ')),
            },
        }

    def action_rms_open_ficha_unlock(self):
        self.ensure_one()
        if not self.env.user.has_group(GROUP_MANAGER):
            raise AccessError('Solo Administración puede autorizar un pedido sin la ficha completa.')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Autorizar sin ficha completa',
            'res_model': 'rms.sale.ficha.unlock',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    def _rms_ficha_unlock(self, reason):
        self.ensure_one()
        if not self.env.user.has_group(GROUP_MANAGER):
            raise AccessError('Solo Administración puede autorizar un pedido sin la ficha completa.')
        reason = (reason or '').strip()
        if not reason:
            raise UserError('Indica el motivo.')
        # sudo: sale.order - campos de solo lectura que pone este botón
        self.sudo().write({'rms_ficha_unlock_reason': reason, 'rms_ficha_unlock_user_id': self.env.uid})
        self.message_post(body=escape('%s autoriza confirmar el pedido sin la ficha completa. Motivo: %s') % (
            self.env.user.name, reason))
