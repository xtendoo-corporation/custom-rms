from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase, new_test_user

COMERCIAL_GROUPS = 'base.group_user,sales_team.group_sale_salesman,custom.comerciales'
MANAGER_GROUP = 'rms_partner_request.group_partner_request_manager'
VAT = 'ESA28017895'


@tagged('post_install', '-at_install')
class TestPartnerRequest(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Como «CUSTOM/Contactos propios» en producción.
        cls.env['ir.rule'].create({
            'name': 'CUSTOM/Contactos propios (prueba solicitudes)',
            'model_id': cls.env.ref('base.model_res_partner').id,
            'groups': [(6, 0, cls.env.ref('custom.comerciales').ids)],
            'domain_force': "['|', ('user_id', '=', user.id), ('user_ids', '!=', False)]",
            'perm_read': True, 'perm_write': True, 'perm_create': True, 'perm_unlink': False,
        })
        # Administración ve todos los contactos (en producción, por esa misma regla).
        cls.env['ir.rule'].create({
            'name': 'Contactos: administración ve todos (prueba solicitudes)',
            'model_id': cls.env.ref('base.model_res_partner').id,
            'groups': [(6, 0, cls.env.ref(MANAGER_GROUP).ids)],
            'domain_force': "[(1, '=', 1)]",
        })
        cls.comercial = new_test_user(cls.env, login='sol_comercial', groups=COMERCIAL_GROUPS)
        cls.other = new_test_user(cls.env, login='sol_otro_comercial', groups=COMERCIAL_GROUPS)
        cls.manager = new_test_user(cls.env, login='sol_gestor', groups='base.group_user,' + MANAGER_GROUP)
        cls.manager2 = new_test_user(cls.env, login='sol_gestor_2', groups='base.group_user,' + MANAGER_GROUP)
        cls.spain = cls.env.ref('base.es')
        cls.state = cls.env['res.country.state'].search([('country_id', '=', cls.spain.id)], limit=1)
        if not cls.state:
            cls.state = cls.env['res.country.state'].create({
                'name': 'Sevilla prueba', 'code': 'SEP', 'country_id': cls.spain.id,
            })
        cls.Request = cls.env['rms.partner.request']

    def _values(self, **extra):
        values = {
            'request_type': 'new_customer', 'is_company': True,
            'partner_name': 'Sonido Giralda S.L.', 'vat': VAT,
            'street': 'Calle Sierpes 1', 'zip': '41004', 'city': 'Sevilla',
            'state_id': self.state.id, 'country_id': self.spain.id,
            'email': 'info@sonidogiralda.example.com',
            'invoice_email': 'facturas@sonidogiralda.example.com',
            'phone': '+34 954 000 000', 'mobile': '+34 600 000 000',
            'contact_name': 'Rocío Prueba', 'notes': 'Cliente de prueba',
        }
        values.update(extra)
        return values

    def _request(self, user=None, **extra):
        return self.Request.with_user(user or self.comercial).create(self._values(**extra))

    def _todo(self, request):
        return request.sudo().activity_ids.filtered(
            lambda a: a.activity_type_id == self.env.ref('mail.mail_activity_data_todo')
        )

    # ------------------------------------------------------------------

    def test_full_flow_creates_partner_and_sets_it_on_lead(self):
        lead = self.env['crm.lead'].with_user(self.comercial).create({
            'name': 'Oportunidad Giralda', 'type': 'opportunity',
            'partner_name': 'Sonido Giralda S.L.', 'contact_name': 'Rocío Prueba',
            'email_from': 'info@sonidogiralda.example.com', 'phone': '+34 954 000 000',
            'street': 'Calle Sierpes 1', 'zip': '41004', 'city': 'Sevilla',
            'state_id': self.state.id, 'country_id': self.spain.id,
            'website': 'https://sonidogiralda.example.com',
        })
        action = lead.with_user(self.comercial).action_rms_request_partner()
        self.assertEqual(action['res_model'], 'rms.partner.request')
        with Form(self.Request.with_user(self.comercial).with_context(**action['context'])) as form:
            # Viene rellena con los datos de la oportunidad.
            self.assertEqual(form.partner_name, 'Sonido Giralda S.L.')
            self.assertEqual(form.contact_name, 'Rocío Prueba')
            self.assertEqual(form.email, 'info@sonidogiralda.example.com')
            self.assertEqual(form.city, 'Sevilla')
            self.assertEqual(form.lead_id, lead)
            form.vat = VAT
            form.invoice_email = 'facturas@sonidogiralda.example.com'
            form.mobile = '+34 600 000 000'
        request = form.save()
        self.assertTrue(request.name.startswith('SOL-ALTA/'))
        self.assertEqual((request.state, request.requester_id), ('draft', self.comercial))
        self.assertEqual(lead.with_user(self.comercial).rms_partner_request_count, 1)
        self.assertEqual(lead.with_user(self.comercial).action_rms_view_partner_requests()['res_id'], request.id)

        request.action_send()
        self.assertEqual(request.state, 'sent')
        # Una actividad para cada gestor.
        self.assertEqual(self._todo(request).user_id, self.manager | self.manager2)
        # El comercial ya no puede cambiarla.
        with self.assertRaises(AccessError):
            request.write({'partner_name': 'Otro nombre'})

        # El gestor retoca un dato y aprueba.
        request_manager = request.with_user(self.manager)
        request_manager.write({'city': 'Sevilla capital'})
        request_manager.action_approve()
        self.assertEqual(request.state, 'approved')
        self.assertEqual(request.approver_id, self.manager)
        partner = request.partner_id.sudo()
        self.assertTrue(partner.is_company)
        self.assertEqual(partner.name, 'Sonido Giralda S.L.')
        self.assertEqual(partner.user_id, self.comercial)
        self.assertFalse(partner.company_id)
        self.assertEqual(partner.vat, VAT)
        self.assertEqual((partner.city, partner.zip, partner.state_id, partner.country_id),
                         ('Sevilla capital', '41004', self.state, self.spain))
        self.assertEqual(partner.email, 'info@sonidogiralda.example.com')
        contact = partner.child_ids.filtered(lambda p: p.type == 'contact')
        self.assertEqual(contact.name, 'Rocío Prueba')
        self.assertEqual(contact.user_id, self.comercial)
        invoice = partner.child_ids.filtered(lambda p: p.type == 'invoice')
        self.assertEqual(invoice.email, 'facturas@sonidogiralda.example.com')
        # Es cliente del comercial: lo ve y puede presupuestarle.
        self.assertTrue(request.partner_id.with_user(self.comercial).rms_is_own_customer)
        self.env['sale.order'].with_user(self.comercial).create({'partner_id': partner.id})
        # Queda puesto en la oportunidad.
        self.assertEqual(lead.partner_id, partner)
        # Actividades cerradas y aviso en el chatter.
        self.assertFalse(self._todo(request))
        self.assertTrue(request.sudo().message_ids.filtered(lambda m: 'Contacto creado' in (m.body or '')))
        # No se puede aprobar dos veces ni borrar.
        with self.assertRaises(UserError):
            request_manager.action_approve()
        with self.assertRaises(UserError):
            request_manager.unlink()

    def test_required_fields_on_send_not_on_save(self):
        request = self.Request.with_user(self.comercial).create({'partner_name': 'A medias'})
        self.assertEqual(request.state, 'draft')
        with self.assertRaises(ValidationError) as error:
            request.action_send()
        message = error.exception.args[0]
        for label in ('NIF', 'Calle', 'Código postal', 'Población', 'Provincia', 'Correo electrónico',
                      'Correo de facturación', 'Teléfono', 'Persona de contacto'):
            self.assertIn(label, message)
        self.assertNotIn('Razón social', message)
        self.assertEqual(request.state, 'draft')
        # Un particular no necesita persona de contacto.
        request.write(self._values(is_company=False, contact_name=False, vat='A28017895'))
        request.action_send()
        self.assertEqual(request.state, 'sent')
        request.with_user(self.manager).action_approve()
        partner = request.partner_id.sudo()
        self.assertFalse(partner.is_company)
        self.assertFalse(partner.child_ids.filtered(lambda p: p.type == 'contact'))

    def test_new_child_of_existing_customer(self):
        parent = self.env['res.partner'].create({
            'name': 'Cliente existente', 'is_company': True, 'user_id': self.comercial.id,
        })
        request = self.Request.with_user(self.comercial).create({
            'request_type': 'new_child', 'parent_id': parent.id, 'child_type': 'delivery',
            'partner_name': 'Almacén Dos Hermanas',
        })
        with self.assertRaises(ValidationError) as error:
            request.action_send()
        self.assertIn('Correo electrónico o Teléfono', error.exception.args[0])
        self.assertIn('Calle', error.exception.args[0])
        self.assertNotIn('NIF', error.exception.args[0])
        request.write({
            'phone': '+34 955 000 000', 'street': 'Polígono 3', 'zip': '41700', 'city': 'Dos Hermanas',
            'state_id': self.state.id, 'country_id': self.spain.id,
        })
        request.action_send()
        request.with_user(self.manager).action_approve()
        child = request.partner_id.sudo()
        self.assertEqual((child.parent_id, child.type, child.city), (parent, 'delivery', 'Dos Hermanas'))
        self.assertEqual(child.user_id, self.comercial)
        # Una persona de contacto no necesita dirección.
        request = self.Request.with_user(self.comercial).create({
            'request_type': 'new_child', 'parent_id': parent.id, 'child_type': 'contact',
            'partner_name': 'Técnico nuevo', 'email': 'tecnico@existente.example.com',
        })
        request.action_send()
        request.with_user(self.manager).action_approve()
        self.assertEqual(request.partner_id.sudo().parent_id, parent)

    def test_duplicate_warning(self):
        other_customer = self.env['res.partner'].create({
            'name': 'Cliente de otro comercial', 'vat': VAT, 'user_id': self.other.id,
        })
        same_email = self.env['res.partner'].create({
            'name': 'Mismo correo', 'email': 'INFO@sonidogiralda.example.com', 'user_id': self.other.id,
        })
        same_name = self.env['res.partner'].create({'name': 'SONIDO GIRALDA, S.A.', 'user_id': self.other.id})
        unrelated = self.env['res.partner'].create({'name': 'Otro distinto', 'vat': 'ESB86561412'})
        # NIF escrito de otra forma: sin prefijo, con guion y en minúsculas.
        request = self._request(vat='a-28017895')
        self.assertEqual(request.sudo().duplicate_partner_ids, other_customer | same_email | same_name)
        self.assertNotIn(unrelated, request.sudo().duplicate_partner_ids)
        # El comercial no ve esos contactos, pero sí el aviso; no bloquea.
        self.assertEqual(request.duplicate_count, 3)
        self.assertFalse(self.env['res.partner'].with_user(self.comercial).search([('id', '=', other_customer.id)]))
        with self.assertRaises(AccessError):
            request.duplicate_partner_ids
        request.write({'vat': VAT})
        request.action_send()
        self.assertEqual(request.state, 'sent')
        self.assertIn('podrían ser el mismo', self._todo(request)[0].note)
        self.assertEqual(request.with_user(self.manager).duplicate_partner_ids, other_customer | same_email | same_name)

        # El gestor la enlaza al existente en vez de crear otro.
        count = self.env['res.partner'].search_count([])
        request_manager = request.with_user(self.manager)
        with self.assertRaises(UserError):
            request_manager.action_link_existing()
        request_manager.link_partner_id = other_customer
        request_manager.action_link_existing()
        self.assertEqual((request.state, request.partner_id.sudo()), ('approved', other_customer))
        self.assertEqual(self.env['res.partner'].search_count([]), count)
        self.assertFalse(self._todo(request))

        # Sin coincidencias no hay aviso.
        clean = self._request(
            partner_name='Empresa sin parecidos', vat='ESB86561412X', email='unico@nadie.example.com',
            invoice_email='unico@nadie.example.com',
        )
        clean.write({'vat': False})
        self.assertEqual(clean.duplicate_count, 0)

    def test_reject_needs_reason_and_can_be_resent(self):
        request = self._request()
        request.action_send()
        request_manager = request.with_user(self.manager)
        with self.assertRaises(ValidationError):
            request_manager.action_reject('   ')
        action = request_manager.action_open_reject_wizard()
        wizard = self.env['rms.partner.request.reject'].with_user(self.manager).with_context(**action['context'])
        wizard.create({'reason': 'Falta el certificado de titularidad'}).action_confirm()
        self.assertEqual(request.state, 'rejected')
        self.assertEqual(request.reject_reason, 'Falta el certificado de titularidad')
        self.assertFalse(self._todo(request))
        self.assertFalse(request.partner_id)
        # El comercial la corrige, la vuelve a borrador y la reenvía.
        request.write({'notes': 'Adjunto el certificado'})
        with self.assertRaises(UserError):
            request.action_send()
        request.action_draft()
        self.assertEqual(request.state, 'draft')
        request.action_send()
        self.assertEqual(request.state, 'sent')
        self.assertFalse(request.reject_reason)
        self.assertEqual(len(self._todo(request)), 2)

    def test_comercial_cannot_approve_nor_see_others(self):
        request = self._request()
        # Ni saltándose el flujo al crear o escribir.
        forced = self.Request.with_user(self.comercial).create(self._values(
            state='approved', requester_id=self.other.id, partner_name='Forzada',
        ))
        self.assertEqual((forced.state, forced.requester_id), ('draft', self.comercial))
        forced = self.Request.with_user(self.comercial).with_context(default_state='sent').create(
            self._values(partner_name='Forzada por contexto'))
        self.assertEqual(forced.state, 'draft')
        with self.assertRaises(AccessError):
            request.write({'state': 'approved'})
        request.action_send()
        for method in ('action_approve', 'action_link_existing', 'action_open_reject_wizard'):
            with self.assertRaises(AccessError):
                getattr(request, method)()
        with self.assertRaises(AccessError):
            request.action_reject('No')
        with self.assertRaises(AccessError):
            request.write({'state': 'approved'})
        with self.assertRaises(AccessError):
            self.env['rms.partner.request.reject'].with_user(self.comercial).create({
                'request_id': request.id, 'reason': 'No',
            })
        self.assertEqual(request.state, 'sent')
        self.assertFalse(request.partner_id)
        # Puede seguir comentando en su solicitud.
        request.message_post(body='¿Cómo va?')

        # Otro comercial no la ve ni la toca.
        other_view = self.Request.with_user(self.other)
        self.assertFalse(other_view.search([('id', '=', request.id)]))
        with self.assertRaises(AccessError):
            request.with_user(self.other).read(['partner_name'])
        with self.assertRaises(AccessError):
            request.with_user(self.other).action_send()
        with self.assertRaises(AccessError):
            request.with_user(self.other).action_approve()
        # El gestor ve todas y las edita.
        self.assertIn(request, self.Request.with_user(self.manager).search([]))
        request.with_user(self.manager).write({'notes': 'Revisada'})
        # Un comercial con permiso para crear contactos tampoco es gestor.
        self.other.group_ids |= self.env.ref('rms_ventas_restriccion_comerciales.group_comerciales_create_contacts')
        self.assertFalse(other_view.search([('id', '=', request.id)]))

    def test_send_without_managers_does_not_fail(self):
        group = self.env.ref(MANAGER_GROUP)
        (self.manager | self.manager2).group_ids -= group
        request = self._request()
        request.action_send()
        self.assertEqual(request.state, 'sent')
        self.assertFalse(self._todo(request))

    def test_multi_company_rule(self):
        company = self.env['res.company'].create({'name': 'Otra compañía solicitudes'})
        request = self.Request.sudo().create(self._values(
            company_id=company.id, requester_id=self.comercial.id, partner_name='De otra compañía',
        ))
        self.assertFalse(self.Request.with_user(self.manager).search([('id', '=', request.id)]))
        self.assertFalse(self.Request.with_user(self.comercial).search([('id', '=', request.id)]))
        self.manager.company_ids |= company
        self.assertTrue(self.Request.with_user(self.manager).with_context(
            allowed_company_ids=(self.manager.company_id | company).ids,
        ).search([('id', '=', request.id)]))
