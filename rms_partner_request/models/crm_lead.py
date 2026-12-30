# -*- coding: utf-8 -*-

from odoo import fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    rms_partner_request_ids = fields.One2many(
        'rms.partner.request', 'lead_id', string='Solicitudes de alta de cliente',
    )
    rms_partner_request_count = fields.Integer(
        string='Nº de solicitudes de alta', compute='_compute_rms_partner_request_count',
    )

    def _compute_rms_partner_request_count(self):
        # Solo las que el usuario puede ver.
        if not self.env['rms.partner.request'].has_access('read'):
            self.rms_partner_request_count = 0
            return
        groups = self.env['rms.partner.request']._read_group(
            [('lead_id', 'in', self.ids)], ['lead_id'], ['__count'],
        )
        counts = {lead.id: count for lead, count in groups}
        for lead in self:
            lead.rms_partner_request_count = counts.get(lead.id, 0)

    def action_rms_request_partner(self):
        """Abre una solicitud de alta nueva con los datos de la oportunidad."""
        self.ensure_one()
        is_company = bool(self.partner_name)
        context = {
            'default_lead_id': self.id,
            'default_request_type': 'new_customer',
            'default_customer_type': 'company' if is_company else 'individual',
            'default_partner_name': self.partner_name or self.contact_name,
            'default_contact_name': self.contact_name if is_company else False,
            'default_email': self.email_from,
            'default_phone': self.phone,
            'default_street': self.street,
            'default_street2': self.street2,
            'default_zip': self.zip,
            'default_city': self.city,
            'default_state_id': self.state_id.id,
            'default_website': self.website,
            'default_company_id': self.company_id.id or self.env.company.id,
        }
        if self.country_id:
            context['default_country_id'] = self.country_id.id
        return {
            'type': 'ir.actions.act_window',
            'name': 'Solicitar alta de cliente',
            'res_model': 'rms.partner.request',
            'view_mode': 'form',
            'context': context,
        }

    def action_rms_view_partner_requests(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('rms_partner_request.action_rms_partner_request')
        action['domain'] = [('lead_id', '=', self.id)]
        action['context'] = {'default_lead_id': self.id}
        requests = self.env['rms.partner.request'].search([('lead_id', '=', self.id)])
        if len(requests) == 1:
            action['views'] = [(False, 'form')]
            action['res_id'] = requests.id
        return action
