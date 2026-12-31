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
# Cliente nuevo: lo mínimo para poder presupuestar (Dirección y Administración,
# 29/12/2026). Sin NIF no se presupuesta: Administración lo comprueba al aprobar.
REQUIRED_NEW_CUSTOMER = ['partner_name', 'vat', 'customer_type', 'pricelist_id', 'user_id', 'email']
# ...con al menos uno de cada grupo: teléfono, y provincia o país.
REQUIRED_NEW_CUSTOMER_ANY = [['phone', 'mobile'], ['state_id', 'country_id']]
# ...y, si es una empresa o administración, la persona de contacto.
REQUIRED_NEW_COMPANY = ['contact_name']
# Lo que Administración debe completar antes de APROBAR un cliente nuevo.
REQUIRED_APPROVE_NEW_CUSTOMER = ['vat', 'street', 'zip', 'city', 'state_id', 'country_id']
# ...y, si es una administración pública, los códigos DIR3 de FACe.
REQUIRED_APPROVE_PUBLIC = ['dir3_oficina_contable', 'dir3_organo_gestor', 'dir3_unidad_tramitadora']
# Persona o dirección nueva de un cliente existente.
REQUIRED_NEW_CHILD = ['parent_id', 'child_type', 'partner_name']
# ...con al menos uno de estos datos de contacto.
REQUIRED_NEW_CHILD_ANY = ['email', 'phone']
# ...y, si es una dirección (de facturación o de entrega), la dirección completa.
REQUIRED_NEW_CHILD_ADDRESS = ['street', 'zip', 'city', 'state_id', 'country_id']
# Actualizar datos de un cliente existente: al menos uno de estos datos.
UPDATE_FIELDS = [
    'vat', 'street', 'email', 'invoice_email', 'phone', 'mobile', 'delivery_hours',
    'payment_method', 'payment_terms_requested', 'iban',
    'dir3_oficina_contable', 'dir3_organo_gestor', 'dir3_unidad_tramitadora',
]
# Personas y direcciones de entrega de un cliente existente: se crean al
# enviar la solicitud, sin esperar a Administración. Las direcciones de
# facturación sí las aprueba Administración.
DIRECT_CHILD_TYPES = ('contact', 'delivery')

CUSTOMER_TYPES = [
    ('company', 'Empresa'),
    ('freelance', 'Autónomo'),
    ('public', 'Administración pública'),
    ('individual', 'Particular'),
]
ACTIVITIES = [
    ('venue', 'Teatro o recinto'),
    ('rental', 'Empresa de alquiler'),
    ('integrator', 'Integrador'),
    ('shop', 'Tienda'),
    ('production', 'Productora'),
    ('other', 'Otra'),
]
VAT_REGIMES = [
    ('general', 'General'),
    ('surcharge', 'Recargo de equivalencia'),
    ('intra', 'Operador intracomunitario (VIES)'),
    ('exempt', 'Exento u otro'),
]
PAYMENT_METHODS = [
    ('transfer', 'Transferencia'),
    ('sepa', 'Domiciliación SEPA'),
    ('confirming', 'Confirming'),
    ('other', 'Otra'),
]
CONTACT_ROLES = [
    ('purchase', 'Compras'),
    ('accounting', 'Administración y pagos'),
    ('technical', 'Técnico'),
    ('other', 'Otro'),
]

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
            ('update', 'Actualizar datos de un cliente existente'),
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
    is_project = fields.Boolean(
        string='Es para un proyecto',
        help='Los presupuestos normales se dan de alta con prioridad. Los proyectos pueden '
             'tardar de 24 a 48 horas: Administración comprueba antes si otro cliente nuestro '
             'está presupuestando lo mismo.')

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
    customer_type = fields.Selection(
        CUSTOMER_TYPES, string='Tipo de cliente', default='company', tracking=True)
    is_company = fields.Boolean(
        string='Es empresa', compute='_compute_is_company', store=True, readonly=False)
    user_id = fields.Many2one(
        'res.users', string='Comercial', tracking=True, domain=[('share', '=', False)],
        default=lambda self: self.env.user,
        help='Vendedor del cliente. Por defecto, quien pide el alta.')
    pricelist_id = fields.Many2one(
        'product.pricelist', string='Tarifa', tracking=True,
        help='Tipo de cliente a efectos de precios (Touring, Integradores…).')
    trade_name = fields.Char(string='Nombre comercial')
    activity = fields.Selection(ACTIVITIES, string='Actividad')
    activity_other = fields.Char(string='Otra actividad')
    vat_regime = fields.Selection(VAT_REGIMES, string='Régimen de IVA')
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
    contact_ids = fields.One2many(
        'rms.partner.request.contact', 'request_id', string='Otros contactos',
        help='Compras, administración y pagos, técnico…')

    # Entrega (si no es la dirección fiscal).
    delivery_street = fields.Char(string='Dirección de entrega')
    delivery_zip = fields.Char(string='C.P. de entrega')
    delivery_city = fields.Char(string='Población de entrega')
    delivery_state_id = fields.Many2one(
        'res.country.state', string='Provincia de entrega',
        domain="[('country_id', '=?', delivery_country_id)]")
    delivery_country_id = fields.Many2one('res.country', string='País de entrega')
    delivery_receiver = fields.Char(string='Persona y teléfono de recepción')
    delivery_hours = fields.Char(string='Horario de recepción')
    delivery_access = fields.Char(string='Condiciones de acceso', help='Muelle de carga, trampilla elevadora…')

    # Facturación y pago: lo que pide el cliente; lo decide Administración.
    requires_po = fields.Boolean(string='Exige número de pedido en la factura')
    payment_method = fields.Selection(PAYMENT_METHODS, string='Forma de pago solicitada')
    payment_method_other = fields.Char(string='Otra forma de pago')
    payment_terms_requested = fields.Char(string='Plazo y días de pago solicitados')
    iban = fields.Char(string='IBAN')
    iban_holder = fields.Char(string='Titular de la cuenta')
    dir3_oficina_contable = fields.Char(string='Oficina contable (DIR3)', size=10)
    dir3_organo_gestor = fields.Char(string='Órgano gestor (DIR3)', size=10)
    dir3_unidad_tramitadora = fields.Char(string='Unidad tramitadora (DIR3)', size=10)
    marketing_consent = fields.Boolean(string='Acepta comunicaciones comerciales')

    # Uso interno.
    category_ids = fields.Many2many(
        'res.partner.category', string='Etiquetas', help='Sector, marcas de interés…')
    origin = fields.Char(string='Origen del cliente')
    payment_term_id = fields.Many2one('account.payment.term', string='Plazo de pago')
    credit_limit = fields.Float(string='Límite de crédito (€)')
    fiscal_position_id = fields.Many2one('account.fiscal.position', string='Posición fiscal')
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

    @api.depends('customer_type')
    def _compute_is_company(self):
        for request in self:
            request.is_company = request.customer_type in ('company', 'public')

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
        if self.request_type in ('new_child', 'update'):
            exclude |= self.parent_id | self.parent_id.commercial_partner_id
            exclude |= self.parent_id.commercial_partner_id.child_ids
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

    def _get_required_fields(self, approve=False):
        """Devuelve (campos obligatorios, grupos de «al menos uno») según el
        tipo de solicitud. Al aprobar se exige además lo que completa
        Administración. Las listas están al principio de este archivo."""
        self.ensure_one()
        if self.request_type == 'update':
            return ['parent_id'], [list(UPDATE_FIELDS)]
        if self.request_type == 'new_child':
            required = list(REQUIRED_NEW_CHILD)
            if self.child_type in ('invoice', 'delivery'):
                required += REQUIRED_NEW_CHILD_ADDRESS
            return required, [list(REQUIRED_NEW_CHILD_ANY)]
        required = list(REQUIRED_NEW_CUSTOMER)
        if self.is_company:
            required += REQUIRED_NEW_COMPANY
        if approve:
            required += REQUIRED_APPROVE_NEW_CUSTOMER
            if self.customer_type == 'public':
                required += REQUIRED_APPROVE_PUBLIC
        return required, [list(group) for group in REQUIRED_NEW_CUSTOMER_ANY]

    def _check_required_fields(self, approve=False):
        for request in self:
            required, any_groups = request._get_required_fields(approve=approve)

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

    def _is_direct(self):
        """Persona o dirección de entrega de un cliente existente: se crea al
        enviar, sin pasar por Administración."""
        self.ensure_one()
        return self.request_type == 'new_child' and self.child_type in DIRECT_CHILD_TYPES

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
            context = self.env.context
            parent_id = vals.get('parent_id', context.get('default_parent_id'))
            if (vals.get('request_type', context.get('default_request_type')) == 'update'
                    and parent_id and not vals.get('partner_name')):
                # Para verla en el listado: el cliente que se actualiza.
                vals['partner_name'] = self.env['res.partner'].sudo().browse(parent_id).commercial_partner_id.name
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
        direct = self.filtered(lambda request: request._is_direct())
        for request in direct:
            # sudo: rms.partner.request, res.partner - una persona o dirección
            # de entrega de un cliente existente no necesita aprobación.
            request_su = request.sudo()
            request_su.write({'reject_reason': False})
            request_su._resolve(request_su._create_partner(), 'Dado de alta al enviar la solicitud: %s')
        pending = self - direct
        # sudo: rms.partner.request - el solicitante deja de poder editarla al enviarla
        pending.sudo().write({'state': 'sent', 'reject_reason': False})
        for request in pending:
            request_su = request.sudo()
            note = request._review_note()
            if request.duplicate_count:
                note += Markup('<br/>') + escape(
                    'Atención: hay %s contacto(s) que podrían ser el mismo. Revísalos antes de aprobar.'
                ) % request.duplicate_count
            managers = request._manager_users()
            for manager in managers:
                # sudo: mail.activity - el comercial asigna la revisión a los gestores
                request_su.activity_schedule(
                    'mail.mail_activity_data_todo', user_id=manager.id,
                    summary=request._review_summary(), note=note,
                )
            if not managers:
                request_su.message_post(body=Markup(
                    'Solicitud enviada. No hay ningún usuario en el grupo «Gestión de solicitudes de alta» '
                    'de esta compañía: avisa a administración.'
                ))
        return True

    def _review_summary(self):
        self.ensure_one()
        if self.request_type == 'update':
            return 'Revisar actualización de datos de cliente'
        if self.request_type == 'new_customer':
            return ('Revisar alta de cliente (proyecto: de 24 a 48 h)' if self.is_project
                    else 'Revisar alta de cliente (presupuesto: prioritaria)')
        return 'Revisar solicitud de alta de cliente'

    def _review_note(self):
        self.ensure_one()
        request_su = self.sudo()
        if self.request_type == 'update':
            return escape('%s pide actualizar los datos de «%s».') % (
                request_su.requester_id.name, self.parent_id.sudo().display_name)
        return escape('%s pide el alta de «%s».') % (request_su.requester_id.name, self.partner_name)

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
            request._check_required_fields(approve=True)
            if request.request_type == 'update':
                request._resolve(request._apply_update(), 'Solicitud aprobada. Datos actualizados en: %s')
            else:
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
        return {'user_id': (self.user_id or self.requester_id).id}

    def _prepare_partner_values(self):
        self.ensure_one()
        values = dict(
            self._common_partner_values(), **self._address_values(),
            name=self.partner_name, is_company=self.is_company, vat=self.vat,
            email=self.email, phone=self.phone, website=self.website,
            comment=self._internal_note(),
            category_id=[(6, 0, self.category_ids.ids)],
        )
        Partner = self.env['res.partner']
        if self.pricelist_id:
            values['property_product_pricelist'] = self.pricelist_id.id
        if self.fiscal_position_id:
            values['property_account_position_id'] = self.fiscal_position_id.id
        if 'customer_rank' in Partner._fields:
            values['customer_rank'] = 1
        if self.credit_limit and 'credit_limit' in Partner._fields:
            values['credit_limit'] = self.credit_limit
        if self.customer_type == 'public' and 'oficina_contable' in Partner._fields:
            # FACe (l10n_es_facturae).
            values.update(
                facturae=True,
                oficina_contable=self.dir3_oficina_contable,
                organo_gestor=self.dir3_organo_gestor,
                unidad_tramitadora=self.dir3_unidad_tramitadora,
            )
        if not (self.is_company and self.contact_name) and self.mobile:
            # Sin persona de contacto, el móvil va como teléfono si no hay otro.
            values['phone'] = self.phone or self.mobile
        # Cliente nuevo: al contado salvo que Administración apruebe otra cosa.
        payment_term = self.payment_term_id or self._default_payment_term()
        if payment_term and 'property_payment_term_id' in Partner._fields:
            values['property_payment_term_id'] = payment_term.id
        # Su primer pedido (y los siguientes) exige la ficha completa.
        values['rms_strict_ficha'] = True
        if self.delivery_hours and not self.delivery_street:
            values['rms_reception_hours'] = self.delivery_hours
        return values

    def _default_payment_term(self):
        """Plazo de pago de un cliente nuevo: contado. Se puede fijar con el
        parámetro rms_partner_request.default_payment_term_id; si no, «[CO]
        Contado» (el de Sage) o el pago inmediato de Odoo."""
        Term = self.env['account.payment.term'].sudo()
        param = self.env['ir.config_parameter'].sudo().get_param('rms_partner_request.default_payment_term_id')
        term = Term.browse(int(param)).exists() if param and param.isdigit() else Term
        if not term:
            term = Term.search([('name', '=', '[CO] Contado')], limit=1)
        return term or self.env.ref('account.account_payment_term_immediate', raise_if_not_found=False) or Term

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
        children += [
            dict(self._common_partner_values(), parent_id=partner.id, type='contact',
                 name=contact.name, function=contact.function or dict(CONTACT_ROLES).get(contact.role),
                 email=contact.email, phone=contact.phone)
            for contact in self.contact_ids
        ]
        if self.delivery_street:
            children.append(dict(
                self._common_partner_values(), parent_id=partner.id, type='delivery',
                name='Entrega', street=self.delivery_street, zip=self.delivery_zip,
                city=self.delivery_city, state_id=self.delivery_state_id.id,
                country_id=(self.delivery_country_id or self.country_id).id,
                comment=self.delivery_receiver, rms_reception_hours=self.delivery_hours,
            ))
        if children:
            Partner.create(children)
        if self.iban:
            self.env['res.partner.bank'].sudo().create({
                'partner_id': partner.id, 'acc_number': self.iban,
                'acc_holder_name': self.iban_holder,
            })
        return partner

    def _apply_update(self):
        """Pasa a la ficha del cliente los datos de una solicitud de
        actualización. Solo lo rellenado; la dirección fiscal, si se indica la
        calle."""
        self.ensure_one()
        # sudo: res.partner, res.partner.bank - lo decide el gestor al aprobar
        partner = self.parent_id.sudo().with_company(self.company_id).commercial_partner_id
        Partner = self.env['res.partner'].sudo().with_company(self.company_id)
        values = {}
        if self.street:
            values.update(self._address_values())
        for name in ('vat', 'email', 'phone'):
            if self[name]:
                values[name] = self[name]
        if self.mobile and not self.phone and not partner.phone:
            values['phone'] = self.mobile
        if self.payment_term_id:
            values['property_payment_term_id'] = self.payment_term_id.id
        if self.dir3_oficina_contable and 'oficina_contable' in Partner._fields:
            values.update(
                facturae=True,
                oficina_contable=self.dir3_oficina_contable,
                organo_gestor=self.dir3_organo_gestor,
                unidad_tramitadora=self.dir3_unidad_tramitadora,
            )
        if self.delivery_hours:
            deliveries = partner.child_ids.filtered(lambda child: child.type == 'delivery')
            (deliveries or partner).write({'rms_reception_hours': self.delivery_hours})
        if values:
            partner.write(values)
        if self.invoice_email:
            invoice = partner.child_ids.filtered(lambda child: child.type == 'invoice')[:1]
            if invoice:
                invoice.email = self.invoice_email
            elif (email_normalize(self.invoice_email) or self.invoice_email) != partner.email_normalized:
                Partner.create(dict(
                    name='Facturación', parent_id=partner.id, type='invoice', email=self.invoice_email,
                    user_id=partner.user_id.id,
                ))
        if self.iban:
            Bank = self.env['res.partner.bank'].sudo()
            acc = re.sub(r'\s', '', self.iban).upper()
            if not partner.bank_ids.filtered(lambda bank: bank.sanitized_acc_number == acc):
                Bank.create({'partner_id': partner.id, 'acc_number': self.iban,
                             'acc_holder_name': self.iban_holder})
        note = self._internal_note()
        if note:
            partner.message_post(body=note)
        return partner

    def _internal_note(self):
        """Notas del cliente con lo que no tiene campo propio en su ficha."""
        self.ensure_one()
        lines = []

        def add(label, value):
            if value:
                lines.append(Markup('<li><b>%s:</b> %s</li>') % (label, value))

        add('Nombre comercial', self.trade_name)
        if self.request_type == 'new_customer':
            add('Tipo de cliente', dict(CUSTOMER_TYPES).get(self.customer_type))
        add('Actividad', self.activity_other if self.activity == 'other'
            else dict(ACTIVITIES).get(self.activity))
        add('Régimen de IVA', dict(VAT_REGIMES).get(self.vat_regime))
        add('Exige número de pedido en la factura', 'Sí' if self.requires_po else False)
        add('Forma de pago solicitada', self.payment_method_other if self.payment_method == 'other'
            else dict(PAYMENT_METHODS).get(self.payment_method))
        add('Plazo de pago solicitado', self.payment_terms_requested)
        add('Recepción de mercancía', self.delivery_receiver)
        add('Horario de recepción', self.delivery_hours)
        add('Condiciones de acceso', self.delivery_access)
        add('Origen del cliente', self.origin)
        add('Acepta comunicaciones comerciales', 'Sí' if self.marketing_consent else False)
        add('Notas', self.notes)
        if not lines:
            return False
        return Markup('<p>Datos de la solicitud %s:</p><ul>%s</ul>') % (
            self.name, Markup('').join(lines))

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


class RmsPartnerRequestContact(models.Model):
    _name = 'rms.partner.request.contact'
    _description = 'Contacto de una solicitud de alta de cliente'

    request_id = fields.Many2one('rms.partner.request', required=True, ondelete='cascade', index=True)
    role = fields.Selection(CONTACT_ROLES, string='Contacto', default='purchase')
    name = fields.Char(string='Nombre', required=True)
    function = fields.Char(string='Cargo')
    phone = fields.Char(string='Teléfono')
    email = fields.Char(string='Correo electrónico')
