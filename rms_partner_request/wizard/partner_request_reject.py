# -*- coding: utf-8 -*-

from odoo import fields, models


class RmsPartnerRequestReject(models.TransientModel):
    _name = 'rms.partner.request.reject'
    _description = 'Rechazar solicitud de alta de cliente'

    request_id = fields.Many2one('rms.partner.request', string='Solicitud', required=True)
    reason = fields.Text(string='Motivo del rechazo', required=True)

    def action_confirm(self):
        self.ensure_one()
        self.request_id.action_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
