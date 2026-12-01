from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSatCronV5(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente cron v5', 'email': 'cron@example.test'})
        cls.product = cls.env['product.product'].create({'name': 'Equipo cron v5'})

    def test_reminders_use_stage_date_when_entry_date_missing(self):
        repairs = self.env['repair.order'].create([
            {'partner_id': self.customer.id, 'product_id': self.product.id},
            {'partner_id': self.customer.id, 'product_id': self.product.id},
        ])
        with patch.object(type(self.env['mail.template']), 'send_mail', autospec=True) as send:
            repairs[0].rms_stage = 'ready'
            repairs[1].rms_stage = 'uncollected'
            repairs.write({'rms_stage_date': fields.Datetime.now() - timedelta(days=91),
                           'rms_ready_date': False, 'rms_rejected_date': False})
            send.reset_mock()
            self.env['repair.order']._cron_rms_pickup_reminders()
            self.assertEqual(send.call_count, 4)
            self.assertTrue(all(call.kwargs['force_send'] is False for call in send.call_args_list))
            self.assertTrue(all(repairs.mapped('rms_reminder_1_sent')))
            self.assertTrue(all(repairs.mapped('rms_reminder_2_sent')))
            self.assertTrue(all(repairs.mapped('rms_not_collected')))
            activities = self.env['mail.activity'].search([
                ('res_model', '=', 'repair.order'), ('res_id', 'in', repairs.ids),
                ('summary', 'in', ['Equipo sin recoger %s' % r.name for r in repairs])])
            self.assertTrue(activities)
            send.reset_mock()
            self.env['repair.order']._cron_rms_pickup_reminders()
            self.assertFalse(send.called)
            self.assertEqual(len(activities), self.env['mail.activity'].search_count([
                ('res_model', '=', 'repair.order'), ('res_id', 'in', repairs.ids),
                ('summary', 'in', ['Equipo sin recoger %s' % r.name for r in repairs])]))

    def test_ready_batch_queues_one_mail_per_contact(self):
        repairs = self.env['repair.order'].create([
            {'partner_id': self.customer.id, 'product_id': self.product.id},
            {'partner_id': self.customer.id, 'product_id': self.product.id},
        ])
        with patch.object(type(self.env['mail.template']), 'send_mail', autospec=True) as send:
            repairs.write({'rms_stage': 'ready'})
            self.assertEqual(send.call_count, 2)
            self.assertTrue(all(call.kwargs['force_send'] is False for call in send.call_args_list))
            self.assertTrue(all(r.rms_ready_date for r in repairs))
