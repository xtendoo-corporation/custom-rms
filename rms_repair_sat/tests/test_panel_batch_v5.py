from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSatPanelBatchV5(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente panel v5'})
        cls.product = cls.env['product.product'].create({'name': 'Equipo panel v5'})

    def _repairs(self, count):
        return self.env['repair.order'].create([
            {'partner_id': self.customer.id, 'product_id': self.product.id} for _ in range(count)])

    def test_stage_history_batch_keeps_one_open_log(self):
        repairs = self._repairs(3)
        repairs.write({'rms_stage': 'diagnosis'})
        self.assertTrue(all(len(r.rms_stage_log_ids) == 2 for r in repairs))
        repairs._rms_sync_stage_log()
        for repair in repairs:
            self.assertEqual(len(repair.rms_stage_log_ids), 2)
            self.assertEqual(repair.rms_stage_log_ids.filtered(lambda log: not log.date_out).stage, 'diagnosis')

    def test_panel_cron_limits_old_delivered_and_cancelled(self):
        repairs = self._repairs(4)
        repairs[1:3].write({'rms_stage': 'delivered'})
        repairs[2].rms_close_date = fields.Date.context_today(repairs[2]) - timedelta(days=61)
        repairs[3].rms_stage = 'cancel'
        model = type(self.env['repair.order'])
        with patch.object(model, '_rms_refresh_panel_amounts', autospec=True) as refresh:
            self.env['repair.order']._cron_rms_panel()
        processed = set().union(*(set(call.args[0].ids) for call in refresh.call_args_list))
        self.assertIn(repairs[0].id, processed)
        self.assertIn(repairs[1].id, processed)
        self.assertNotIn(repairs[2].id, processed)
        self.assertNotIn(repairs[3].id, processed)

    def test_panel_amount_refresh_does_not_write_unchanged(self):
        repairs = self._repairs(2)
        repairs._rms_refresh_panel_amounts()
        repairs.flush_recordset(['write_date'])
        old_dates = repairs.mapped('write_date')
        repairs._rms_refresh_panel_amounts()
        repairs.flush_recordset(['write_date'])
        self.assertEqual(repairs.mapped('write_date'), old_dates)
