from odoo.tests import TransactionCase
from odoo.exceptions import AccessError


class TestSatSettingsV7(TransactionCase):
    def test_settings_save_and_load(self):
        wizard = self.env['rms.sat.settings'].create({'spare_return_days': 45, 'parts_discount': 25,
                                                       'reminder_1_days': 14})
        wizard.action_save()
        values = self.env['rms.sat.settings'].default_get(['spare_return_days', 'parts_discount', 'reminder_1_days'])
        self.assertEqual(values['spare_return_days'], 45)
        self.assertEqual(values['parts_discount'], 25)
        self.assertEqual(values['reminder_1_days'], 14)

    def test_non_manager_cannot_save(self):
        user = self.env['res.users'].create({'name': 'SAT técnico ajustes', 'login': 'sat_settings_tech',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id, self.env.ref('rms_repair_sat.group_sat_technician').id])]})
        wizard = self.env['rms.sat.settings'].create({})
        with self.assertRaises(AccessError):
            wizard.with_user(user).action_save()
