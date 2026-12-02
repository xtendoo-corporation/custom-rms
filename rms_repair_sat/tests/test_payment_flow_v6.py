from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSatPaymentFlowV6(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.warehouse.code = 'RMS1'
        cls.env['stock.warehouse']._rms_setup_sat()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente cobro v6'})
        cls.equipment = cls.env['product.product'].create({'name': 'Equipo cobro v6', 'is_storable': True,
                                                           'tracking': 'none'})
        cls.part = cls.env['product.product'].create({'name': 'Pieza cobro v6', 'is_storable': True,
            'tracking': 'serial', 'list_price': 100, 'taxes_id': [Command.clear()]})
        cls.service = cls.env['product.product'].create({'name': 'Servicio cobro v6', 'type': 'service',
                                                          'list_price': 100, 'taxes_id': [Command.clear()]})

    def _repair(self, with_parts=False):
        order = self.env['sale.order'].create({'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.service.id, 'product_uom_qty': 1,
                                           'price_unit': 100, 'tax_ids': [Command.clear()]})]})
        values = {'partner_id': self.customer.id, 'product_id': self.equipment.id, 'rms_site': 'madrid',
                  'sale_order_id': order.id, 'rms_stage': 'quoted'}
        if with_parts:
            values['move_ids'] = [Command.create({'product_id': self.part.id, 'product_uom_qty': 1,
                                                   'repair_line_type': 'add'})]
        repair = self.env['repair.order'].create(values)
        self.env['stock.quant']._update_available_quantity(
            self.equipment, repair.product_location_src_id, 1)
        return repair

    def _activities(self, repair, kind):
        activity_type = self.env.ref('rms_repair_sat.activity_type_sat_' + kind)
        return self.env['mail.activity'].search([('res_model', '=', 'repair.order'),
            ('res_id', '=', repair.id), ('activity_type_id', '=', activity_type.id)])

    def _invoice(self, repair, amount=100, qty=1):
        return self.env['account.move'].create({'move_type': 'out_invoice', 'partner_id': self.customer.id,
            'invoice_line_ids': [Command.create({'name': 'Servicio SAT', 'quantity': qty, 'price_unit': amount,
                'tax_ids': [Command.clear()], 'sale_line_ids': [Command.set(repair.sale_order_id.order_line.ids)]})]})

    def test_confirm_does_not_start_stage_until_repair_start(self):
        repair = self._repair()
        repair.action_validate()
        self.assertEqual(repair.state, 'confirmed')
        self.assertEqual(repair.rms_stage, 'quoted')
        with self.assertRaisesRegex(UserError, 'Falta el cobro'):
            repair.action_repair_start()
        self.assertEqual(repair.rms_stage, 'quoted')
        repair.action_rms_force_payment()
        repair.action_repair_start()
        self.assertEqual(repair.state, 'under_repair')
        self.assertEqual(repair.rms_stage, 'repair')

    def test_choose_new_does_not_start_stage(self):
        repair = self._repair()
        repair.action_rms_choose_new()
        self.assertEqual(repair.rms_stage, 'quoted')
        self.assertEqual(repair.rms_parts_choice, 'new')

    def test_choose_used_does_not_start_stage(self):
        repair = self.env['repair.order'].create({'partner_id': self.customer.id, 'product_id': self.equipment.id,
            'rms_site': 'madrid', 'move_ids': [Command.create({'product_id': self.part.id,
                'product_uom_qty': 1, 'repair_line_type': 'add'})]})
        repair.action_create_sale_order()
        self.assertEqual(repair.rms_stage, 'quoted')
        repair.action_rms_add_used_alternative()
        repair.action_rms_choose_used()
        self.assertEqual(repair.rms_stage, 'quoted')
        self.assertEqual(repair.rms_parts_choice, 'used')

    def test_force_payment_closes_only_payment_activity(self):
        repair = self._repair()
        repair._rms_schedule_admin_activity('payment')
        repair._rms_schedule_admin_activity('invoice')
        payment = self._activities(repair, 'payment')
        invoice = self._activities(repair, 'invoice')
        self.assertTrue(payment)
        self.assertTrue(invoice)
        repair.action_rms_force_payment()
        self.assertFalse(any(payment.mapped('active')))
        self.assertTrue(all(invoice.mapped('active')))

    def test_warranty_or_pay_later_start_closes_payment_activity(self):
        for warranty in (True, False):
            with self.subTest(warranty=warranty):
                customer = self.env['res.partner'].create({'name': 'Exento v6 %s' % warranty,
                                                             'rms_sat_pay_later': not warranty})
                repair = self._repair()
                repair.write({'partner_id': customer.id, 'under_warranty': warranty})
                repair.action_validate()
                repair._rms_schedule_admin_activity('payment')
                activity = self._activities(repair, 'payment')
                self.assertTrue(activity)
                repair.action_repair_start()
                self.assertFalse(any(activity.mapped('active')))
                self.assertEqual(repair.rms_stage, 'repair')

    def test_invoice_activity_closes_only_when_full_invoice_posted(self):
        repair = self._repair()
        repair.sale_order_id.action_confirm()
        repair._rms_schedule_admin_activity('invoice')
        activity = self._activities(repair, 'invoice')
        self.assertTrue(activity)
        first = self._invoice(repair, amount=50, qty=0.5)
        first.action_post()
        self.assertTrue(all(activity.mapped('active')), 'Una factura parcial no debe cerrar el aviso.')
        second = self._invoice(repair, amount=150, qty=0.5)
        second.action_post()
        self.assertFalse(any(activity.mapped('active')))

    def test_invoice_payment_closes_payment_activity_with_feedback(self):
        repair = self._repair()
        repair.sale_order_id.action_confirm()
        repair._rms_schedule_admin_activity('payment')
        activity = self._activities(repair, 'payment')
        self.assertTrue(activity)
        invoice = self._invoice(repair)
        invoice.action_post()
        self.assertTrue(all(activity.mapped('active')), 'Contabilizar no equivale a cobrar.')
        wizard = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({})
        wizard.action_create_payments()
        repair.invalidate_recordset(['rms_paid'])
        self.assertTrue(repair.rms_paid)
        self.assertFalse(any(activity.mapped('active')))
        self.assertTrue(any('Cobrado' in (message.body or '') for message in repair.message_ids))

    def test_partial_payment_keeps_activity_until_all_invoices_paid(self):
        repair = self._repair()
        repair.sale_order_id.action_confirm()
        repair._rms_schedule_admin_activity('payment')
        activity = self._activities(repair, 'payment')
        invoices = self._invoice(repair, amount=100, qty=0.5) | self._invoice(repair, amount=100, qty=0.5)
        invoices.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoices[0].ids).create({}).action_create_payments()
        repair.invalidate_recordset(['rms_paid'])
        self.assertFalse(repair.rms_paid)
        self.assertTrue(all(activity.mapped('active')))
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoices[1].ids).create({}).action_create_payments()
        repair.invalidate_recordset(['rms_paid'])
        self.assertTrue(repair.rms_paid)
        self.assertFalse(any(activity.mapped('active')))
