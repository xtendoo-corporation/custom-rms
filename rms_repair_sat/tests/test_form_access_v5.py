from lxml import etree

from odoo import Command
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSatFormAccessV5(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env['product.product'].create({'name': 'Equipo formulario SAT', 'type': 'service'})
        cls.tag = cls.env['repair.tags'].create({'name': 'Etiqueta de prueba'})
        cls.accessory = cls.env.ref('rms_repair_sat.accessory_none')
        cls.factory = cls.env['res.partner'].create({'name': 'Fábrica formulario SAT'})
        cls.bill = cls.env['account.move'].create({
            'move_type': 'in_invoice', 'partner_id': cls.factory.id,
            'invoice_line_ids': [Command.create({'name': 'Reparación', 'quantity': 1, 'price_unit': 25})],
        })
        cls.users = {
            'warehouse': new_test_user(cls.env, login='sat_v5_form_warehouse',
                                       groups='rms_repair_sat.group_sat_warehouse'),
            'technician': new_test_user(cls.env, login='sat_v5_form_technician',
                                        groups='rms_repair_sat.group_sat_technician'),
            'commercial': new_test_user(cls.env, login='sat_v5_form_commercial', groups='custom.comerciales'),
        }
        cls.repairs = {}
        for role, user in cls.users.items():
            customer = cls.env['res.partner'].create({'name': 'Cliente formulario ' + role, 'user_id': user.id})
            order = cls.env['sale.order'].create({
                'partner_id': customer.id, 'user_id': user.id,
                'order_line': [Command.create({'product_id': cls.product.id, 'product_uom_qty': 1, 'price_unit': 100})],
            })
            invoice = cls.env['account.move'].create({
                'move_type': 'out_invoice', 'partner_id': customer.id,
                'invoice_line_ids': [Command.create({'name': 'Servicio', 'quantity': 1, 'price_unit': 100,
                                                     'sale_line_ids': [Command.set(order.order_line.ids)]})],
            })
            assert invoice in order.invoice_ids
            cls.repairs[role] = cls.env['repair.order'].create({
                'partner_id': customer.id, 'product_id': cls.product.id, 'sale_order_id': order.id,
                'rms_factory_partner_id': cls.factory.id, 'rms_factory_bill_ids': [Command.set(cls.bill.ids)],
                'rms_accessory_ids': [Command.set(cls.accessory.ids)], 'tag_ids': [Command.set(cls.tag.ids)],
            })

    def _form_read(self, role):
        user = self.users[role]
        repair = self.repairs[role].with_user(user)
        self.assertEqual(repair.partner_id.id, self.repairs[role].partner_id.id)
        view = self.env['repair.order'].with_user(user).get_views(
            [[self.env.ref('rms_repair_sat.view_repair_order_form_sat').id, 'form']], {})
        arch = etree.fromstring(view['views']['form']['arch'].encode())
        model_fields = view['models']['repair.order']['fields']
        allowed = self.env['repair.order'].with_user(user).fields_get()
        specification = {}
        for node in arch.iter('field'):
            name = node.get('name')
            if name not in model_fields or name not in allowed:
                continue
            field_type = model_fields[name]['type']
            specification[name] = ({'fields': {'display_name': {}}}
                                   if field_type in ('many2one', 'one2many', 'many2many') else {})
        self.assertIn('name', specification)
        self.assertIn('tag_ids', specification)
        self.assertNotIn('rms_factory_bill_ids', specification)
        rows = repair.web_read(specification)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], repair.id)
        self.assertEqual({tag['id'] for tag in rows[0]['tag_ids']}, {self.tag.id})
        self.assertFalse(rows[0]['rms_paid'])

    def test_form_warehouse_without_account_access(self):
        self._form_read('warehouse')

    def test_form_technician_without_account_access(self):
        self._form_read('technician')

    def test_form_commercial_without_account_or_tag_write_access(self):
        self._form_read('commercial')
        tags = self.env['repair.tags'].with_user(self.users['commercial'])
        self.assertTrue(tags.check_access_rights('read', raise_exception=False))
        self.assertFalse(tags.check_access_rights('write', raise_exception=False))
