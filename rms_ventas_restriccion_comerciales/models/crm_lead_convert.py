# -*- coding: utf-8 -*-

from odoo import api, models

from .restrictions import cannot_create_contacts


def _without_create_option(env, res):
    """Quita «Crear un nuevo cliente» de las opciones del campo «action»."""
    if 'action' in res and res['action'].get('selection') and cannot_create_contacts(env):
        res['action']['selection'] = [
            option for option in res['action']['selection']
            if option[0] not in ('create', 'each_exist_or_create')
        ]
    return res


class CrmLead2opportunityPartner(models.TransientModel):
    _inherit = 'crm.lead2opportunity.partner'

    # A un comercial que no puede crear contactos no se le ofrece «Crear un
    # nuevo cliente» al convertir una iniciativa: enlaza un cliente existente
    # o la convierte sin cliente y pide el alta. Si aun así llega la acción
    # «create» al servidor, res.partner.create la rechaza.

    @api.depends('lead_id')
    def _compute_action(self):
        super()._compute_action()
        if cannot_create_contacts(self.env):
            for convert in self:
                if convert.action != 'exist':
                    convert.action = 'exist'

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        return _without_create_option(self.env, super().fields_get(allfields, attributes))

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form' and cannot_create_contacts(self.env):
            # Solo queda «enlazar a un cliente existente», y el cliente es
            # opcional (sin cliente, la oportunidad se crea sin enlazar).
            for node in arch.xpath("//field[@name='action']"):
                node.set('invisible', '1')
            for node in arch.xpath("//field[@name='partner_id']"):
                node.set('required', '0')
                node.set('placeholder', 'Sin cliente (pide el alta con una solicitud)')
        return arch, view


class CrmLead2opportunityPartnerMass(models.TransientModel):
    _inherit = 'crm.lead2opportunity.partner.mass'

    @api.depends('lead_tomerge_ids')
    def _compute_action(self):
        super()._compute_action()
        if cannot_create_contacts(self.env):
            for convert in self:
                if convert.action != 'exist':
                    convert.action = 'exist'


class CrmQuotationPartner(models.TransientModel):
    _inherit = 'crm.quotation.partner'

    @api.model
    def default_get(self, fields):
        result = super().default_get(fields)
        if result.get('action') == 'create' and cannot_create_contacts(self.env):
            result['action'] = 'nothing'
        return result

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        return _without_create_option(self.env, super().fields_get(allfields, attributes))
