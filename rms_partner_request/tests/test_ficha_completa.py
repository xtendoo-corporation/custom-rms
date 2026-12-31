from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .test_partner_request import MANAGER_GROUP, PartnerRequestCase


@tagged('post_install', '-at_install')
class TestFichaCompleta(PartnerRequestCase):
    """Segunda fase (Dirección y Administración, 30-31/12/2026): los pedidos de
    clientes dados de alta con solicitud exigen la ficha completa; a los demás
    clientes solo se les avisa. Al contado por defecto. Actualización de datos
    por solicitud."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seller = new_test_user(
            cls.env, login='ficha_vendedor', groups='base.group_user,sales_team.group_sale_manager')
        cls.admin_user = new_test_user(
            cls.env, login='ficha_administracion',
            groups='base.group_user,sales_team.group_sale_manager,' + MANAGER_GROUP)
        cls.product = cls.env['product.product'].create({'name': 'Altavoz ficha', 'list_price': 100})

    def _approved_customer(self, **extra):
        request = self._request(**extra)
        request.action_send()
        request.with_user(self.manager).action_approve()
        return request.partner_id.sudo()

    def _order(self, partner, user=None):
        return self.env['sale.order'].with_user(user or self.seller).create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 1})],
        })

    def test_new_customer_order_needs_full_ficha(self):
        partner = self._approved_customer()
        self.assertTrue(partner.rms_strict_ficha)
        # Al contado por defecto.
        self.assertEqual(partner.property_payment_term_id, self.Request._default_payment_term())
        self.assertTrue(partner.property_payment_term_id)
        order = self._order(partner)
        self.assertEqual(order.rms_ficha_missing, 'Horario de recepción')
        with self.assertRaises(UserError) as error:
            order.action_confirm()
        self.assertIn('Horario de recepción', error.exception.args[0])
        self.assertEqual(order.state, 'draft')
        # Solo Administración autoriza un pedido urgente, con motivo.
        with self.assertRaises(AccessError):
            order.action_rms_open_ficha_unlock()
        with self.assertRaises(AccessError):
            order._rms_ficha_unlock('Urgente')
        order_admin = order.with_user(self.admin_user)
        with self.assertRaises(UserError):
            order_admin._rms_ficha_unlock('  ')
        self.env['rms.sale.ficha.unlock'].with_user(self.admin_user).create({
            'order_id': order.id, 'reason': 'Montaje mañana',
        }).action_apply()
        self.assertEqual(order.rms_ficha_unlock_user_id, self.admin_user)
        self.assertIn('Montaje mañana', str(order.message_ids[:1].body))
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

        # El comercial pide completar la ficha; con la ficha completa, sin autorización.
        action = self._order(partner).action_rms_request_update()
        self.assertEqual(action['context']['default_request_type'], 'update')
        update = self.Request.with_user(self.comercial).with_context(**action['context']).create({
            'delivery_hours': 'L-V de 8 a 14 h',
        })
        self.assertEqual((update.parent_id, update.partner_name), (partner, partner.name))
        update.action_send()
        self.assertIn('actualización', self._todo(update)[:1].summary)
        update.with_user(self.manager).action_approve()
        self.assertEqual(partner.rms_reception_hours, 'L-V de 8 a 14 h')
        order = self._order(partner)
        self.assertFalse(order.rms_ficha_missing)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')

    def test_new_customer_with_full_data_confirms(self):
        partner = self._approved_customer(
            delivery_street='Muelle 3', delivery_zip='41700', delivery_city='Dos Hermanas',
            delivery_state_id=self.state.id, delivery_receiver='Paco, 600000000',
            delivery_hours='8 a 15 h',
        )
        delivery = partner.child_ids.filtered(lambda child: child.type == 'delivery')
        self.assertEqual(delivery.rms_reception_hours, '8 a 15 h')
        delivery.phone = '600000000'
        order = self._order(partner)
        order.partner_shipping_id = delivery
        self.assertFalse(order.rms_ficha_missing)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        self.assertFalse(order.activity_ids)

    def test_old_customer_is_only_warned(self):
        partner = self.env['res.partner'].create({'name': 'Cliente de Sage', 'is_company': True})
        self.assertFalse(partner.rms_strict_ficha)
        order = self._order(partner)
        for label in ('CIF/NIF', 'Dirección fiscal completa', 'Correo de facturación'):
            self.assertIn(label, order.rms_ficha_missing)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        activity = order.activity_ids
        self.assertEqual(activity.summary, 'Completar la ficha del cliente')
        self.assertEqual(activity.user_id, self.seller)
        self.assertIn('CIF/NIF', str(activity.note))
        # No se vuelve a pedir en el siguiente pedido (sí pasados 90 días).
        order2 = self._order(partner)
        order2.action_confirm()
        self.assertFalse(order2.activity_ids)
        partner.rms_ficha_reminder_date = fields.Date.subtract(fields.Date.today(), days=91)
        order3 = self._order(partner)
        order3.action_confirm()
        self.assertTrue(order3.activity_ids)

    def test_update_request(self):
        partner = self._approved_customer()
        term = self.env['account.payment.term'].create({'name': '30 días ficha'})
        Request = self.Request.with_user(self.comercial)
        # Hay que indicar algún dato.
        empty = Request.create({'request_type': 'update', 'parent_id': partner.id, 'notes': 'Nada'})
        with self.assertRaises(ValidationError):
            empty.action_send()
        update = Request.create({
            'request_type': 'update', 'parent_id': partner.id, 'country_id': False,
            'invoice_email': 'pagos@sonidogiralda.example.com', 'payment_method': 'sepa',
            'iban': 'ES9121000418450200051332', 'iban_holder': 'Sonido Giralda S.L.',
            'payment_terms_requested': 'Recibo a 30 días',
        })
        update.action_send()
        self.assertEqual(update.duplicate_count, 0)
        with self.assertRaises(AccessError):
            update.action_approve()
        # Otra forma de pago: la aprueba Administración.
        update.with_user(self.manager).write({'payment_term_id': term.id})
        update.with_user(self.manager).action_approve()
        self.assertEqual(update.state, 'approved')
        self.assertEqual(partner.property_payment_term_id, term)
        invoice = partner.child_ids.filtered(lambda child: child.type == 'invoice')
        self.assertEqual(invoice.email, 'pagos@sonidogiralda.example.com')
        self.assertEqual(partner.bank_ids.sanitized_acc_number, 'ES9121000418450200051332')
        # Sin calle no se toca la dirección fiscal.
        self.assertEqual((partner.street, partner.country_id), ('Calle Sierpes 1', self.spain))
        self.assertIn('Recibo a 30 días', str(partner.message_ids[:1].body))

        # Cambio de dirección fiscal y del mismo IBAN (no se duplica).
        update2 = Request.create({
            'request_type': 'update', 'parent_id': partner.id, 'street': 'Calle Tetuán 3',
            'zip': '41001', 'city': 'Sevilla', 'state_id': self.state.id, 'country_id': self.spain.id,
            'iban': 'ES91 2100 0418 4502 0005 1332',
        })
        update2.action_send()
        update2.with_user(self.manager).action_approve()
        self.assertEqual(partner.street, 'Calle Tetuán 3')
        self.assertEqual(len(partner.bank_ids), 1)

    def test_project_flag_in_review_activity(self):
        quote = self._request()
        quote.action_send()
        self.assertIn('prioritaria', self._todo(quote)[:1].summary)
        project = self._request(partner_name='Proyecto Teatro S.L.', vat='ESB86561412', is_project=True,
                                email='teatro@example.com')
        project.action_send()
        self.assertIn('proyecto', self._todo(project)[:1].summary)
