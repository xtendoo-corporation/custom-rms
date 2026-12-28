# -*- coding: utf-8 -*-

from odoo import api, models

from .restrictions import cannot_create_contacts, no_create_partner_fields


class Base(models.AbstractModel):
    _inherit = 'base'

    # Un comercial que no puede crear contactos no ve «Crear…» ni «Crear y
    # editar…» en ningún desplegable de contactos (cliente de la oportunidad o
    # del presupuesto, direcciones, asistentes a una reunión, seguidores...).
    # Es solo interfaz: el bloqueo real está en res.partner.create.

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        # La vista procesada se cachea una sola vez para todos los usuarios.
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (cannot_create_contacts(self.env),)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type in ('form', 'list', 'kanban') and cannot_create_contacts(self.env):
            no_create_partner_fields(self, arch)
        return arch, view
