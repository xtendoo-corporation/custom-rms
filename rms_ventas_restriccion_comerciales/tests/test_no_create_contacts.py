from unittest.mock import patch

from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase, new_test_user

from ..models.restrictions import CREATE_CONTACTS_ERROR

COMERCIAL_GROUPS = 'base.group_user,sales_team.group_sale_salesman,custom.comerciales'
CREATE_GROUP = 'rms_ventas_restriccion_comerciales.group_comerciales_create_contacts'


@tagged('post_install', '-at_install')
class TestNoCreateContacts(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env.ref('custom.comerciales', raise_if_not_found=False):
            group = cls.env['res.groups'].create({'name': 'Comerciales prueba alta'})
            cls.env['ir.model.data'].create({
                'module': 'custom', 'name': 'comerciales',
                'model': 'res.groups', 'res_id': group.id,
            })
        # Como «CUSTOM/Contactos propios» en producción: deja crear al
        # comercial los contactos en los que se pone de Vendedor.
        cls.env['ir.rule'].create({
            'name': 'CUSTOM/Contactos propios (prueba alta)',
            'model_id': cls.env.ref('base.model_res_partner').id,
            'groups': [(6, 0, cls.env.ref('custom.comerciales').ids)],
            'domain_force': "['|', ('user_id', '=', user.id), ('user_ids', '!=', False)]",
            'perm_read': True, 'perm_write': True, 'perm_create': True, 'perm_unlink': False,
        })
        # Los responsables de ventas ven todos los contactos (en producción,
        # por esa misma regla).
        cls.env['ir.rule'].create({
            'name': 'Contactos: responsables de ventas ven todos (prueba alta)',
            'model_id': cls.env.ref('base.model_res_partner').id,
            'groups': [(6, 0, cls.env.ref('sales_team.group_sale_manager').ids)],
            'domain_force': "[(1, '=', 1)]",
        })
        cls.user = new_test_user(cls.env, login='alta_comercial', groups=COMERCIAL_GROUPS)
        # Como Álvaro Elena: comercial y además responsable de casi todo.
        cls.manager_comercial = new_test_user(
            cls.env, login='alta_comercial_manager',
            groups=COMERCIAL_GROUPS + ',sales_team.group_sale_manager,base.group_partner_manager',
        )
        cls.allowed = new_test_user(cls.env, login='alta_comercial_permitido', groups=COMERCIAL_GROUPS + ',' + CREATE_GROUP)
        cls.sale_manager = new_test_user(
            cls.env, login='alta_sale_manager',
            groups='base.group_user,sales_team.group_sale_manager,base.group_partner_manager',
        )
        # Administración: puede crear contactos (grupo «Puede crear contactos»).
        cls.administracion = new_test_user(
            cls.env, login='alta_administracion',
            groups='base.group_user,sales_team.group_sale_manager,base.group_partner_manager,' + CREATE_GROUP,
        )
        cls.partner = cls.env['res.partner'].create({
            'name': 'Cliente alta', 'is_company': True, 'user_id': cls.user.id,
        })

    def _assert_blocked(self, func):
        with self.assertRaises(AccessError) as error:
            func()
        self.assertEqual(error.exception.args[0], CREATE_CONTACTS_ERROR)

    def test_comercial_cannot_create(self):
        for user in (self.user, self.manager_comercial):
            Partner = self.env['res.partner'].with_user(user)
            self._assert_blocked(lambda: Partner.create({'name': 'Nuevo', 'user_id': user.id}))
            self._assert_blocked(lambda: Partner.create([
                {'name': 'Nuevo 1', 'user_id': user.id}, {'name': 'Nuevo 2', 'user_id': user.id},
            ]))
            self._assert_blocked(lambda: Partner.name_create('Alta rápida'))
            self._assert_blocked(lambda: Partner.find_or_create('Nuevo <nuevo.alta@example.com>'))
            # Una clave de contexto que mande el cliente web no lo salta.
            self._assert_blocked(lambda: Partner.with_context(
                default_user_id=user.id, mail_create_nosubscribe=True, tracking_disable=True, install_mode=True,
            ).create({'name': 'Nuevo'}))
        self.assertFalse(self.env['res.partner'].search([('name', 'in', ('Nuevo', 'Nuevo 1', 'Alta rápida'))]))

    def test_no_restriction_without_group_record(self):
        # Base con el código nuevo pero sin actualizar el módulo (producción
        # tras reiniciar): el grupo no existe y no se restringe nada.
        self.env['ir.model.data'].search([
            ('module', '=', CREATE_GROUP.split('.')[0]), ('name', '=', CREATE_GROUP.split('.')[1]),
        ]).unlink()
        self.env.registry.clear_cache()
        partner = self.env['res.partner'].with_user(self.user).create({'name': 'Sin grupo', 'user_id': self.user.id})
        self.assertTrue(partner)

    def test_comercial_cannot_create_child_of_own_customer(self):
        Partner = self.env['res.partner'].with_user(self.user)
        for child_type in ('contact', 'invoice', 'delivery'):
            self._assert_blocked(lambda: Partner.create({
                'name': 'Hijo', 'parent_id': self.partner.id, 'type': child_type, 'user_id': self.user.id,
            }))
        # Tampoco anidado al escribir en su cliente (como lo manda el cliente
        # web: Odoo ejecuta los comandos anidados de contactos con el usuario
        # de la petición, que en un test es el superusuario), ni duplicándolo.
        with patch.object(self.env.transaction, 'default_env', self.env(user=self.user.id)):
            self._assert_blocked(lambda: self.partner.with_user(self.user).write({
                'child_ids': [(0, 0, {'name': 'Hijo anidado', 'user_id': self.user.id})],
            }))
        self._assert_blocked(lambda: self.partner.with_user(self.user).copy())
        self.assertFalse(self.partner.child_ids)

    def test_comercial_cannot_create_from_form(self):
        def create_from_form():
            form = Form(self.env['res.partner'].with_user(self.user))
            # La ficha de contacto oculta casi todo a los comerciales.
            if 'name' in form._view['fields'] and not form._get_modifier('name', 'invisible'):
                form.name = 'Desde el formulario'
            form.save()
        self._assert_blocked(create_from_form)

    def test_comercial_cannot_create_converting_lead(self):
        lead = self.env['crm.lead'].with_user(self.user).create({
            'name': 'Iniciativa alta', 'type': 'lead',
            'contact_name': 'Persona alta', 'partner_name': 'Empresa alta', 'email_from': 'alta@example.com',
        })
        Wizard = self.env['crm.lead2opportunity.partner'].with_user(self.user).with_context(
            active_model='crm.lead', active_id=lead.id, active_ids=lead.ids,
        )
        # No se le ofrece crear el cliente...
        wizard = Wizard.create({})
        self.assertEqual(wizard.action, 'exist')
        self.assertNotIn('create', dict(Wizard.fields_get(['action'])['action']['selection']))
        arch = etree.fromstring(Wizard.get_view(view_type='form')['arch'])
        self.assertEqual(arch.xpath("//field[@name='action']")[0].get('invisible'), '1')
        # ...y si lo fuerza, el servidor lo rechaza.
        forced = Wizard.create({'action': 'create'})
        self._assert_blocked(forced.action_apply)
        self._assert_blocked(lambda: lead.with_user(self.user)._handle_partner_assignment(create_missing=True))
        self.assertFalse(lead.partner_id)
        self.assertFalse(self.env['res.partner'].search([('name', 'in', ('Persona alta', 'Empresa alta'))]))
        # Sin cliente, la conversión funciona.
        wizard.action_apply()
        self.assertEqual(lead.type, 'opportunity')
        self.assertFalse(lead.partner_id)
        # Presupuesto desde la oportunidad: por defecto, sin enlazar cliente.
        Quotation = self.env['crm.quotation.partner'].with_user(self.user).with_context(
            active_model='crm.lead', active_id=lead.id,
        )
        self.assertEqual(Quotation.default_get(['action', 'lead_id', 'partner_id'])['action'], 'nothing')
        self.assertNotIn('create', dict(Quotation.fields_get(['action'])['action']['selection']))
        self._assert_blocked(Quotation.create({'action': 'create', 'lead_id': lead.id}).action_apply)

    def test_admin_wizard_still_offers_create(self):
        lead = self.env['crm.lead'].create({
            'name': 'Iniciativa admin', 'type': 'lead', 'contact_name': 'Persona admin alta',
        })
        Wizard = self.env['crm.lead2opportunity.partner'].with_user(self.administracion).with_context(
            active_model='crm.lead', active_id=lead.id, active_ids=lead.ids,
        )
        self.assertIn('create', dict(Wizard.fields_get(['action'])['action']['selection']))
        wizard = Wizard.create({})
        self.assertEqual(wizard.action, 'create')
        wizard.action_apply()
        self.assertEqual(lead.partner_id.name, 'Persona admin alta')

    def test_allowed_users_can_create(self):
        # Comercial con el grupo «Puede crear contactos».
        partner = self.env['res.partner'].with_user(self.allowed).create({
            'name': 'Creado por comercial con permiso', 'user_id': self.allowed.id,
        })
        self.assertTrue(partner.exists())
        name_created = self.env['res.partner'].with_user(self.allowed).with_context(
            default_user_id=self.allowed.id,
        ).name_create('Alta rápida permitida')
        self.assertTrue(name_created)
        # Administración.
        partner = self.env['res.partner'].with_user(self.administracion).create({'name': 'Creado por administración'})
        self.assertTrue(partner.exists())
        child = self.env['res.partner'].with_user(self.administracion).create({
            'name': 'Hijo de administración', 'parent_id': self.partner.id,
        })
        self.assertEqual(child.parent_id, self.partner)
        # Un administrador de Odoo.
        admin = new_test_user(self.env, login='alta_admin_odoo', groups='base.group_user,base.group_system,sales_team.group_sale_manager,base.group_partner_manager')
        self.assertTrue(self.env['res.partner'].with_user(admin).create({'name': 'Creado por el admin'}))
        # sudo (código del sistema, solicitudes de alta aprobadas...).
        partner = self.env['res.partner'].with_user(self.user).sudo().create({'name': 'Creado con sudo'})
        self.assertTrue(partner.exists())
        # Al dar el grupo al comercial, deja de estar bloqueado.
        self.user.group_ids |= self.env.ref(CREATE_GROUP)
        partner = self.env['res.partner'].with_user(self.user).create({'name': 'Ya puede', 'user_id': self.user.id})
        self.assertTrue(partner.exists())

    def test_views_hide_create(self):
        def options(model, user, name='partner_id', view_type='form'):
            arch = etree.fromstring(self.env[model].with_user(user).get_view(view_type=view_type)['arch'])
            return [node.get('options') or '' for node in arch.xpath("//field[@name='%s']" % name)]

        for model in ('crm.lead', 'sale.order', 'crm.quotation.partner'):
            restricted = options(model, self.user)
            self.assertTrue(restricted, model)
            for value in restricted:
                self.assertIn("'no_create': True", value, model)
                self.assertIn("'no_quick_create': True", value, model)
            self.assertTrue(options(model, self.sale_manager), model)
            for value in options(model, self.sale_manager):
                self.assertIn("'no_create': True", value, model)
            self.assertFalse(any("'no_quick_create': True" in value for value in options(model, self.administracion)), model)
            self.assertFalse(any("'no_quick_create': True" in value for value in options(model, self.allowed)), model)
        # También las direcciones del presupuesto.
        for name in ('partner_invoice_id', 'partner_shipping_id'):
            for value in options('sale.order', self.user, name):
                self.assertIn("'no_create': True", value, name)
        # Conserva las opciones que ya tuviera el campo.
        for value in options('crm.lead', self.user):
            self.assertNotIn('None', value)

        # Sin botón Nuevo en Contactos.
        for view_type in ('list', 'kanban', 'form'):
            arch = etree.fromstring(self.env['res.partner'].with_user(self.user).get_view(view_type=view_type)['arch'])
            self.assertEqual(arch.get('create'), '0', view_type)
            for user in (self.administracion, self.allowed):
                arch = etree.fromstring(self.env['res.partner'].with_user(user).get_view(view_type=view_type)['arch'])
                self.assertNotEqual(arch.get('create'), '0', view_type)

    def test_only_administration_creates(self):
        # Solo Administración: un responsable de ventas que no es comercial,
        # o cualquier otro usuario interno, tampoco puede crear contactos.
        logistica = new_test_user(self.env, login='alta_logistica', groups='base.group_user,base.group_partner_manager')
        for user in (self.sale_manager, logistica):
            self._assert_blocked(lambda user=user: self.env['res.partner'].with_user(user).create({'name': 'No'}))
            self._assert_blocked(lambda user=user: self.env['res.partner'].with_user(user).create({
                'name': 'Hijo no', 'parent_id': self.partner.id,
            }))

    def test_fiscal_data_only_administration(self):
        customer = self.env['res.partner'].create({
            'name': 'Cliente fiscal', 'is_company': True, 'vat': 'ESA28017895',
            'street': 'Calle Sierpes 1', 'city': 'Sevilla',
        })
        person = self.env['res.partner'].create({'name': 'Persona fiscal', 'parent_id': customer.id})
        as_sale_manager = customer.with_user(self.sale_manager)
        # Lo que no es fiscal sí se puede cambiar, y escribir el mismo valor no es un cambio.
        as_sale_manager.write({'phone': '+34 954 111 222', 'vat': 'ESA28017895', 'city': 'Sevilla'})
        for vals in ({'vat': 'ESB86561412'}, {'name': 'Otro nombre'}, {'street': 'Otra calle'},
                     {'is_company': False}):
            with self.assertRaises(AccessError):
                as_sale_manager.write(vals)
        with self.assertRaises(AccessError):
            person.with_user(self.sale_manager).write({'parent_id': False})
        # Administración sí.
        customer.with_user(self.administracion).write({'street': 'Calle Tetuán 3'})
        self.assertEqual(customer.street, 'Calle Tetuán 3')
        self.assertEqual(person.street, 'Calle Tetuán 3')

    def test_pricelist_only_administration_with_reason(self):
        # Tarifas activadas, como en producción.
        self.env.ref('base.group_user').implied_ids |= self.env.ref('product.group_product_pricelist')
        touring = self.env['product.pricelist'].create({'name': 'Touring alta'})
        installer = self.env['product.pricelist'].create({'name': 'Instalador alta'})
        customer = self.env['res.partner'].create({
            'name': 'Cliente tarifa', 'is_company': True, 'property_product_pricelist': touring.id,
        })
        person = self.env['res.partner'].create({'name': 'Persona tarifa', 'parent_id': customer.id})
        self.assertEqual(customer.property_product_pricelist, touring)
        # Ni un responsable de ventas ni un comercial cambian el tipo de cliente,
        # tampoco escribiendo el campo interno ni en una persona del cliente.
        for user in (self.sale_manager, self.manager_comercial):
            for vals in ({'property_product_pricelist': installer.id},
                         {'specific_property_product_pricelist': installer.id}):
                for partner in (customer, person):
                    with self.assertRaises(AccessError):
                        partner.with_user(user).write(vals)
        # Escribir la misma tarifa no es un cambio.
        customer.with_user(self.sale_manager).write({'property_product_pricelist': touring.id})
        Wizard = self.env['rms.partner.pricelist.change']
        with self.assertRaises(AccessError):
            Wizard.with_user(self.sale_manager).create({
                'partner_id': customer.id, 'pricelist_id': installer.id, 'reason': 'x',
            }).action_apply()
        # Administración sí, y queda anotado con el motivo (una sola vez, en el cliente).
        messages = customer.message_ids
        Wizard.with_user(self.administracion).create({
            'partner_id': customer.id, 'pricelist_id': installer.id, 'reason': 'Pasa a ser instalador',
        }).action_apply()
        self.assertEqual(customer.property_product_pricelist, installer)
        self.assertEqual(person.property_product_pricelist, installer)
        notes = customer.message_ids - messages
        self.assertEqual(len(notes), 1)
        for text in ('Touring alta', 'Instalador alta', 'Pasa a ser instalador'):
            self.assertIn(text, str(notes.body))
        self.assertFalse(person.message_ids.filtered(lambda m: 'Tipo de cliente' in str(m.body)))
