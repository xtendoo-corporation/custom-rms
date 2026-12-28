# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .restrictions import CREATE_CONTACTS_ERROR, cannot_create_contacts, own_customers_domain


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # Oportunidades (de cualquier tipo) y presupuestos de la empresa del
    # contacto. Se usan en la regla que deja a un comercial leer los contactos
    # de la empresa de las oportunidades y presupuestos que tiene asignados.
    rms_commercial_crm_lead_ids = fields.One2many(
        comodel_name='crm.lead',
        inverse_name='rms_commercial_partner_id',
        string='Oportunidades de la empresa',
    )
    rms_commercial_sale_order_ids = fields.One2many(
        comodel_name='sale.order',
        inverse_name='rms_commercial_partner_id',
        string='Presupuestos de la empresa',
    )

    rms_is_own_customer = fields.Boolean(
        string='Es cliente mío',
        compute='_compute_rms_is_own_customer',
        search='_search_rms_is_own_customer',
        help='El Vendedor del cliente (o de su empresa) es el usuario o uno de '
             'los comerciales cuyos clientes lleva también.',
    )

    @api.depends_context('uid')
    def _compute_rms_is_own_customer(self):
        own = self.filtered_domain(own_customers_domain(self.env))
        for partner in self:
            partner.rms_is_own_customer = partner in own

    def _search_rms_is_own_customer(self, operator, value):
        if operator in ('=', '!='):
            values, negate = {bool(value)}, operator == '!='
        elif operator in ('in', 'not in'):
            values, negate = {bool(v) for v in value}, operator == 'not in'
        else:
            raise UserError('Operador de búsqueda no admitido: %s' % operator)
        if len(values) != 1:
            # True y False a la vez: todos o ninguno.
            return [('id', '=', 0)] if negate else []
        domain = own_customers_domain(self.env)
        return domain if (True in values) != negate else ['!'] + domain

    @api.model_create_multi
    def create(self, vals_list):
        # Los comerciales no dan de alta contactos (ni empresas, ni personas de
        # contacto, ni direcciones): piden el alta a administración. Se
        # comprueba aquí para cubrir todas las vías: app Contactos, alta rápida
        # desde un desplegable, conversión de iniciativas, importación, correo...
        # No hay ninguna clave de contexto que lo salte: solo sudo o el grupo.
        if vals_list and not self.env.su and cannot_create_contacts(self.env):
            raise AccessError(CREATE_CONTACTS_ERROR)
        return super().create(vals_list)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type in ('list', 'kanban', 'form') and cannot_create_contacts(self.env):
            # Sin botón Nuevo (ni importar o duplicar) en Contactos. La clave
            # de caché de la vista ya distingue a estos usuarios (models/base.py).
            arch.set('create', '0')
            if view_type == 'form':
                arch.set('duplicate', '0')
            else:
                arch.set('import', '0')
        return arch, view
