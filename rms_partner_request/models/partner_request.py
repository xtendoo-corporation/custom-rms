# -*- coding: utf-8 -*-

import re

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import email_normalize

GROUP_MANAGER = 'rms_partner_request.group_partner_request_manager'

# ---------------------------------------------------------------------------
# Datos obligatorios al ENVIAR la solicitud (el borrador se guarda incompleto).
# Administración decide esta lista: se cambia solo aquí.
# ---------------------------------------------------------------------------
# Cliente nuevo.
REQUIRED_NEW_CUSTOMER = [
    'partner_name', 'vat', 'street', 'zip', 'city', 'state_id', 'country_id',
    'email', 'invoice_email', 'phone',
]
# Cliente nuevo que además es empresa.
REQUIRED_NEW_COMPANY = ['contact_name']
# Persona o dirección nueva de un cliente existente.
REQUIRED_NEW_CHILD = ['parent_id', 'child_type', 'partner_name']
# ...con al menos uno de estos datos de contacto.
REQUIRED_NEW_CHILD_ANY = ['email', 'phone']
# ...y, si es una dirección (de facturación o de entrega), la dirección completa.
REQUIRED_NEW_CHILD_ADDRESS = ['street', 'zip', 'city', 'state_id', 'country_id']

# Campos que solo cambian los botones (o un gestor): un comercial no puede
# escribirlos directamente.
PROTECTED_FIELDS = (
    'name', 'state', 'requester_id', 'partner_id', 'link_partner_id',
    'reject_reason', 'approver_id', 'approval_date',
)

# Formas jurídicas que se ignoran al comparar nombres.
_LEGAL_SUFFIX_RE = re.compile(r'[\s,]+(s\.?\s?l\.?\s?u?\.?|s\.?\s?a\.?\s?u?\.?|s\.?\s?c\.?|s\.?\s?l\.?\s?l\.?)$', re.IGNORECASE)


def normalize_vat(vat):
    """NIF sin espacios, guiones ni prefijo de país, en mayúsculas."""
    vat = re.sub(r'[^A-Za-z0-9]', '', vat or '').upper()
    return vat[2:] if vat.startswith('ES') else vat


class RmsPartnerRequest(models.Model):
    _name = 'rms.partner.request'
    _description = 'Solicitud de alta de cliente'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _check_company_auto = True
    # El comercial puede comentar en su solicitud aunque ya no pueda editarla.
    _mail_post_access = 'read'

    name = fields.Char(string='Número', required=True, copy=False, readonly=True, default='Nueva')
    state = fields.Selection(
        selection=[
            ('draft', 'Borrador'),
            ('sent', 'Enviada'),
            ('approved', 'Aprobada'),
            ('rejected', 'Rechazada'),
        ],
        string='Estado', default='draft', required=True, copy=False, tracking=True, index=True,
    )
    request_type = fields.Selection(
        selection=[
            ('new_customer', 'Cliente nuevo'),
            ('new_child', 'Persona o dirección de un cliente existente'),
        ],
        string='Tipo de solicitud', default='new_customer', required=True,
    )
    requester_id = fields.Many2one(
        'res.users', string='Solicitante', required=True, readonly=True, copy=False, index=True,
        default=lambda self: self.env.user, tracking=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, readonly=True,
        default=lambda self: self.env.company,
    )
    lead_id = fields.Many2one('crm.lead', string='Oportunidad', copy=False, index=True, check_company=True)

    # Persona o dirección de un cliente existente.
    parent_id = fields.Many2one('res.partner', string='Cliente existente', check_company=True)
    child_type = fields.Selection(
        selection=[
            ('contact', 'Persona de contacto'),
            ('invoice', 'Dirección de facturación'),
            ('delivery', 'Dirección de entrega'),
        ],
        string='Qué se da de alta', default='contact',
    )

    # Datos del contacto.
    is_company = fields.Boolean(string='Es empresa', default=True)
    partner_name = fields.Char(string='Razón social / Nombre', tracking=True)
    vat = fields.Char(string='NIF')
    street = fields.Char(string='Calle')
    street2 = fields.Char(string='Calle 2')
    zip = fields.Char(string='Código postal')
    city = fields.Char(string='Población')
    state_id = fields.Many2one(
        'res.country.state', string='Provincia', domain="[('country_id', '=?', country_id)]",
    )
    country_id = fields.Many2one(
        'res.country', string='País',
        default=lambda self: self.env.ref('base.es', raise_if_not_found=False),
    )
    email = fields.Char(string='Correo electrónico')
    invoice_email = fields.Char(string='Correo de facturación')
    phone = fields.Char(string='Teléfono')
    mobile = fields.Char(string='Móvil')
    website = fields.Char(string='Sitio web')
    contact_name = fields.Char(string='Persona de contacto')
    payment_term_id = fields.Many2one('account.payment.term', string='Forma de pago propuesta')
    notes = fields.Text(string='Notas')

    # Resolución.
    reject_reason = fields.Text(string='Motivo del rechazo', readonly=True, copy=False, tracking=True)
    partner_id = fields.Many2one(
        'res.partner', string='Contacto', readonly=True, copy=False,
        help='Contacto creado al aprobar la solicitud, o contacto existente al que se enlazó.',
    )
    link_partner_id = fields.Many2one(
        'res.partner', string='Contacto existente', copy=False,
        groups=GROUP_MANAGER,
        help='Si el cliente ya existe, elígelo y pulsa «Enlazar a contacto existente»: '
             'la solicitud se aprueba sin crear nada.',
    )
    approver_id = fields.Many2one('res.users', string='Resuelta por', readonly=True, copy=False)
    approval_date = fields.Datetime(string='Fecha de resolución', readonly=True, copy=False)

    # Posibles duplicados. La lista solo la ven los gestores (pueden ser
    # clientes de otros comerciales); el solicitante ve el aviso con el número.
    duplicate_partner_ids = fields.Many2many(
        'res.partner', string='Posibles duplicados', compute='_compute_duplicates', compute_sudo=True,
        groups=GROUP_MANAGER,
    )
    duplicate_count = fields.Integer(
        string='Nº de posibles duplicados', compute='_compute_duplicates', compute_sudo=True,
    )
    can_edit = fields.Boolean(compute='_compute_can_edit')

    # ------------------------------------------------------------------
    # Permisos
    # ------------------------------------------------------------------

    def _is_manager(self):
        return self.env.su or self.env.user.has_group(GROUP_MANAGER)

    def _check_manager(self):
        if not self._is_manager():
            raise AccessError('Solo administración (grupo «Gestión de solicitudes de alta») puede resolver las solicitudes de alta.')

    def _check_requester_or_manager(self):
        if not self._is_manager() and any(request.requester_id != self.env.user for request in self):
            raise AccessError('Solo puedes gestionar tus propias solicitudes de alta.')

    @api.depends('state')
    @api.depends_context('uid')
    def _compute_can_edit(self):
        manager = self._is_manager()
        for request in self:
            if manager:
                request.can_edit = request.state != 'approved'
            else:
                request.can_edit = request.state in ('draft', 'rejected')

    # ------------------------------------------------------------------
    # Duplicados
    # ------------------------------------------------------------------

    def _duplicate_name_key(self):
        """Nombre sin forma jurídica (S.L., S.A...) para compararlo con ilike."""
        self.ensure_one()
        name = _LEGAL_SUFFIX_RE.sub('', (self.partner_name or '').strip()).strip(' ,.')
        return name if len(name) >= 4 else ''

    def _find_duplicate_partners(self):
        """Contactos que podrían ser el mismo: mismo NIF (sin prefijo, espacios
        ni guiones), mismo correo o nombre muy parecido. Se busca con sudo,
        entre todos los contactos y no solo los que ve el solicitante."""
        self.ensure_one()
        Partner = self.env['res.partner'].sudo().with_context(active_test=False)
        duplicates = Partner.browse()
        vat = normalize_vat(self.vat)
        if len(vat) >= 5:
            candidates = Partner.search([('vat', 'ilike', vat[-5:])])
            duplicates |= candidates.filtered(lambda partner: normalize_vat(partner.vat) == vat)
        emails = {email_normalize(email) for email in (self.email, self.invoice_email) if email}
        emails.discard(False)
        if emails:
            duplicates |= Partner.search([('email_normalized', 'in', list(emails))])
        name = self._duplicate_name_key()
        if name:
            domain = [('name', 'ilike', name)]
            if self.request_type == 'new_child' and self.parent_id:
                # Una persona o dirección solo se repite dentro de su cliente.
                domain.append(('id', 'child_of', self.parent_id.commercial_partner_id.id))
            duplicates |= Partner.search(domain, limit=20)
        # Ni el contacto resultante de la solicitud ni el cliente al que se añade.
        exclude = self.partner_id | self.partner_id.child_ids
        if self.request_type == 'new_child':
            exclude |= self.parent_id
        # Los usuarios internos no son clientes.
        return (duplicates - exclude).filtered(lambda partner: partner.partner_share)

    @api.depends('vat', 'email', 'invoice_email', 'partner_name', 'request_type', 'parent_id', 'partner_id')
    def _compute_duplicates(self):
        for request in self:
            duplicates = request._find_duplicate_partners()
            request.duplicate_partner_ids = duplicates
            request.duplicate_count = len(duplicates)

    # ------------------------------------------------------------------
    # Datos obligatorios
    # ------------------------------------------------------------------

    def _get_required_fields(self):
        """Devuelve (campos obligatorios, grupos de «al menos uno») según el
        tipo de solicitud. Las listas están al principio de este archivo."""
        self.ensure_one()
        if self.request_type == 'new_child':
            required = list(REQUIRED_NEW_CHILD)
            if self.child_type in ('invoice', 'delivery'):
                required += REQUIRED_NEW_CHILD_ADDRESS
            return required, [list(REQUIRED_NEW_CHILD_ANY)]
        required = list(REQUIRED_NEW_CUSTOMER)
        if self.is_company:
            required += REQUIRED_NEW_COMPANY
        return required, []

    def _check_required_fields(self):
        for request in self:
            required, any_groups = request._get_required_fields()

            def label(name):
                return request._fields[name].string

            def empty(name):
                value = request[name]
                return not (value.strip() if isinstance(value, str) else value)

            missing = [label(name) for name in required if empty(name)]
            missing += [
                ' o '.join(label(name) for name in group)
                for group in any_groups if all(empty(name) for name in group)
            ]
            if missing:
                raise ValidationError(
                    'Faltan datos obligatorios en la solicitud %s:\n- %s' % (request.name, '\n- '.join(missing))
                )

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        manager = self._is_manager()
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            if not manager:
                # Un comercial siempre crea borradores a su nombre.
                for field in PROTECTED_FIELDS:
                    vals.pop(field, None)
                vals['requester_id'] = self.env.uid
            if not vals.get('name') or vals['name'] == 'Nueva':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('rms.partner.request') or 'Nueva'
        if not manager:
            # Tampoco por valores por defecto del contexto.
            self = self.with_context({
                key: value for key, value in self.env.context.items()
                if not (key.startswith('default_') and key[8:] in PROTECTED_FIELDS)
            })
        return super().create(vals_list)

    def write(self, vals):
        if not self._is_manager() and set(vals) & set(PROTECTED_FIELDS):
            raise AccessError('No puedes cambiar el estado ni la resolución de una solicitud de alta: usa los botones.')
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_approved(self):
        if any(request.state == 'approved' for request in self):
            raise UserError('No se puede eliminar una solicitud aprobada.')

    @api.onchange('country_id')
    def _onchange_country_id(self):
        if self.state_id and self.state_id.country_id != self.country_id:
            self.state_id = False

    @api.onchange('state_id')
    def _onchange_state_id(self):
        if self.state_id:
            self.country_id = self.state_id.country_id

    # ------------------------------------------------------------------
    # Flujo
    # ------------------------------------------------------------------

    def _manager_users(self):
        """Gestores que reciben la actividad de revisar la solicitud."""
        self.ensure_one()
        group = self.env.ref(GROUP_MANAGER, raise_if_not_found=False)
        if not group:
            return self.env['res.users']
        return group.sudo().all_user_ids.filtered(
            lambda user: user.active and not user.share and self.company_id in user.company_ids
        )

    def action_send(self):
        self._check_requester_or_manager()
        for request in self:
            if request.state != 'draft':
                raise UserError('Solo se pueden enviar solicitudes en borrador (%s).' % request.name)
        self._check_required_fields()
        # sudo: rms.partner.request - el solicitante deja de poder editarla al enviarla
        self.sudo().write({'state': 'sent', 'reject_reason': False})
        for request in self:
            request_su = request.sudo()
            note = escape('%s pide el alta de «%s».') % (request_su.requester_id.name, request.partner_name)
            if request.duplicate_count:
                note += Markup('<br/>') + escape(
                    'Atención: hay %s contacto(s) que podrían ser el mismo. Revísalos antes de aprobar.'
                ) % request.duplicate_count
            managers = request._manager_users()
            for manager in managers:
                # sudo: mail.activity - el comercial asigna la revisión a los gestores
                request_su.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary='Revisar solicitud de alta de cliente', note=note,
                )
            if not managers:
                request_su.message_post(body=Markup(
                    'Solicitud enviada. No hay ningún usuario en el grupo «Gestión de solicitudes de alta» '
                    'de esta compañía: avisa a administración.'
                ))
        return True

    def action_draft(self):
        self._check_requester_or_manager()
        for request in self:
            if request.state != 'rejected':
                raise UserError('Solo se pueden volver a borrador las solicitudes rechazadas (%s).' % request.name)
        # sudo: rms.partner.request - el estado solo lo cambian los botones
        self.sudo().write({'state': 'draft'})
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        self._check_manager()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Rechazar solicitud',
            'res_model': 'rms.partner.request.reject',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def action_reject(self, reason):
        self._check_manager()
        reason = (reason or '').strip()
        if not reason:
            raise ValidationError('Indica el motivo del rechazo.')
        for request in self:
            if request.state != 'sent':
                raise UserError('Solo se pueden rechazar solicitudes enviadas (%s).' % request.name)
        self.write({
            'state': 'rejected', 'reject_reason': reason,
            'approver_id': self.env.uid, 'approval_date': fields.Datetime.now(),
        })
        for request in self:
            request._close_activities('Solicitud rechazada')
            request.message_post(
                body=escape('Solicitud rechazada: %s') % reason,
                partner_ids=request.requester_id.sudo().partner_id.ids,
            )
        return True

    def action_approve(self):
        """Crea el contacto con los datos de la solicitud."""
        self._check_manager()
        for request in self:
            if request.state != 'sent':
                raise UserError('Solo se pueden aprobar solicitudes enviadas (%s).' % request.name)
            request._check_required_fields()
            request._resolve(request._create_partner(), 'Solicitud aprobada. Contacto creado: %s')
        return True

    def action_link_existing(self):
        """Aprueba la solicitud sin crear nada: el cliente ya existía."""
        self._check_manager()
        for request in self:
            if request.state != 'sent':
                raise UserError('Solo se pueden enlazar solicitudes enviadas (%s).' % request.name)
            if not request.link_partner_id:
                raise UserError('Elige primero el contacto existente al que enlazar la solicitud.')
            request._resolve(request.link_partner_id, 'Solicitud aprobada sin crear contacto. Ya existía: %s')
        return True

    def _resolve(self, partner, message):
        self.ensure_one()
        self.write({
            'state': 'approved', 'partner_id': partner.id,
            'approver_id': self.env.uid, 'approval_date': fields.Datetime.now(),
        })
        if self.lead_id and not self.lead_id.sudo().partner_id:
            # sudo: crm.lead - el gestor puede no tener acceso a la oportunidad
            # del comercial; es la que él mismo indicó en la solicitud.
            self.lead_id.sudo().partner_id = partner
        self._close_activities('Solicitud aprobada')
        self.message_post(
            body=escape(message) % partner.sudo().display_name,
            partner_ids=self.requester_id.sudo().partner_id.ids,
        )

    def _close_activities(self, feedback):
        self.ensure_one()
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        # sudo: mail.activity - cada gestor tiene la suya; al resolverla uno, se cierran todas
        activities = self.sudo().activity_ids.filtered(lambda activity: activity.activity_type_id == todo)
        if activities:
            activities.action_feedback(feedback=feedback)

    # ------------------------------------------------------------------
    # Creación del contacto
    # ------------------------------------------------------------------

    def _address_values(self):
        self.ensure_one()
        return {
            'street': self.street, 'street2': self.street2, 'zip': self.zip, 'city': self.city,
            'state_id': self.state_id.id, 'country_id': self.country_id.id,
        }

    def _common_partner_values(self):
        """El contacto queda a nombre del comercial solicitante (Vendedor), para
        que sea «cliente suyo». Sin compañía, como el resto de contactos de
        producción: se comparten entre todas las empresas del grupo."""
        self.ensure_one()
        return {'user_id': self.requester_id.id}

    def _prepare_partner_values(self):
        self.ensure_one()
        values = dict(
            self._common_partner_values(), **self._address_values(),
            name=self.partner_name, is_company=self.is_company, vat=self.vat,
            email=self.email, phone=self.phone, website=self.website,
            comment=self.notes,
        )
        if not (self.is_company and self.contact_name) and self.mobile:
            # Sin persona de contacto, el móvil va como teléfono si no hay otro.
            values['phone'] = self.phone or self.mobile
        if self.payment_term_id and 'property_payment_term_id' in self.env['res.partner']._fields:
            values['property_payment_term_id'] = self.payment_term_id.id
        return values

    def _prepare_contact_person_values(self, company):
        self.ensure_one()
        return dict(
            self._common_partner_values(),
            name=self.contact_name, parent_id=company.id, type='contact',
            email=self.email, phone=self.mobile or self.phone,
        )

    def _prepare_invoice_address_values(self, company):
        self.ensure_one()
        return dict(
            self._common_partner_values(), **self._address_values(),
            name=self.partner_name, parent_id=company.id, type='invoice',
            email=self.invoice_email,
        )

    def _prepare_child_values(self):
        self.ensure_one()
        values = dict(
            self._common_partner_values(),
            name=self.partner_name, parent_id=self.parent_id.id, type=self.child_type or 'contact',
            email=self.email, phone=self.phone or self.mobile, comment=self.notes,
        )
        if self.child_type in ('invoice', 'delivery') or self.street:
            values.update(self._address_values())
        return values

    def _create_partner(self):
        """Devuelve el contacto principal creado: la empresa o persona del
        cliente nuevo, o la persona/dirección añadida al cliente existente."""
        self.ensure_one()
        # sudo: res.partner - el alta la decide el gestor al aprobar; no
        # depende de sus permisos sobre contactos.
        Partner = self.env['res.partner'].sudo().with_company(self.company_id)
        if self.request_type == 'new_child':
            return Partner.create(self._prepare_child_values())
        partner = Partner.create(self._prepare_partner_values())
        children = []
        if self.is_company and self.contact_name:
            children.append(self._prepare_contact_person_values(partner))
        invoice_email = email_normalize(self.invoice_email) or self.invoice_email
        if invoice_email and invoice_email != (email_normalize(self.email) or self.email):
            # El correo de facturación distinto del general va en una
            # dirección de facturación del cliente.
            children.append(self._prepare_invoice_address_values(partner))
        if children:
            Partner.create(children)
        return partner

    # ------------------------------------------------------------------
    # Navegación
    # ------------------------------------------------------------------

    def action_open_partner(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'res.partner',
            'view_mode': 'form',
            'res_id': self.partner_id.id,
        }
