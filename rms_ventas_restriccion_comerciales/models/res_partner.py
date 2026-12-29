# -*- coding: utf-8 -*-

from markupsafe import escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .restrictions import (
    CREATE_CONTACTS_ERROR, DETACH_CONTACT_ERROR, FISCAL_DATA_ERROR, PRICELIST_ERROR,
    cannot_create_contacts, changed_fiscal_fields, changed_pricelists, own_customers_domain,
)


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
        # Solo Administración da de alta contactos (ni empresas, ni personas de
        # contacto, ni direcciones): el resto pide el alta con una solicitud. Se
        # comprueba aquí para cubrir todas las vías: app Contactos, alta rápida
        # desde un desplegable, conversión de iniciativas, importación, correo...
        # No hay ninguna clave de contexto que lo salte: solo sudo o el grupo.
        if vals_list and not self.env.su and cannot_create_contacts(self.env):
            raise AccessError(CREATE_CONTACTS_ERROR)
        return super().create(vals_list)

    def write(self, vals):
        # Quien no puede crear contactos tampoco cambia los datos fiscales de
        # un cliente ni separa una persona o dirección de su cliente (sería
        # crear un cliente nuevo). Sí puede cambiar lo demás (teléfono,
        # correo...) donde las reglas de registro se lo permitan.
        # El tipo de cliente (tarifa) tampoco: decide los descuentos.
        pricelist_changes = changed_pricelists(self, vals)
        if not self.env.su and cannot_create_contacts(self.env):
            if 'parent_id' in vals and not vals['parent_id'] and self.filtered('parent_id'):
                raise AccessError(DETACH_CONTACT_ERROR)
            if changed_fiscal_fields(self, vals):
                raise AccessError(FISCAL_DATA_ERROR)
            if pricelist_changes:
                raise AccessError(PRICELIST_ERROR)
        # La escritura interna con la que Odoo guarda la tarifa no se anota otra vez.
        if not pricelist_changes or self.env.context.get('rms_pricelist_logged'):
            return super().write(vals)
        res = super(ResPartner, self.with_context(rms_pricelist_logged=True)).write(vals)
        self._log_pricelist_changes(pricelist_changes)
        return res

    def _log_pricelist_changes(self, changes):
        """Deja anotado en la ficha cada cambio de tipo de cliente, con el
        motivo si viene del botón «Cambiar tipo de cliente». Solo en el
        cliente: Odoo copia la tarifa a sus personas y direcciones."""
        reason = self.env.context.get('rms_pricelist_change_reason')
        for partner, old in changes.items():
            if partner.parent_id:
                continue
            body = escape('Tipo de cliente (tarifa): %s → %s.') % (
                old.display_name or 'ninguna', partner.sudo().property_product_pricelist.display_name or 'ninguna',
            )
            if reason:
                body += escape(' Motivo: %s') % reason
            partner.message_post(body=body)

    def action_rms_change_pricelist(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cambiar tipo de cliente',
            'res_model': 'rms.partner.pricelist.change',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_partner_id': self.commercial_partner_id.id},
        }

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
