import json

from odoo.tests import TransactionCase, new_test_user, tagged
from ..dedup_hooks import _TARGETS, uninstall_hook


@tagged('post_install', '-at_install')
class TestStandardAccess(TransactionCase):
    def test_menu_and_print_visibility(self):
        user = new_test_user(self.env, login='sat_access_v2',
                             groups='stock.group_stock_user,rms_repair_sat.group_sat_warehouse')
        menu = self.env.ref('repair.menu_repair_order')
        self.assertTrue(menu.with_user(user)._filter_visible_menus())
        self.assertEqual(menu.with_context(lang='es_ES').name, 'SAT')
        for xmlid in ('repair.repair_order_menu', 'repair.repair_menu_config'):
            self.assertFalse(self.env.ref(xmlid).with_user(user)._filter_visible_menus())
        self.assertEqual(self.env.ref('rms_repair_sat.menu_rms_sat_repairs').parent_id, menu)
        self.assertFalse(self.env.ref('rms_repair_sat.menu_rms_sat_root', raise_if_not_found=False))
        reports = self.env['ir.actions.actions'].with_user(user).get_bindings('repair.order').get('report', [])
        ids = {report['id'] for report in reports}
        self.assertNotIn(self.env.ref('repair.action_report_repair_order').id, ids)
        for xmlid in ('rms_repair_sat.action_report_receipt', 'rms_repair_sat.action_report_pickup',
                      'rms_repair_sat.action_report_label_equipment', 'rms_repair_sat.action_report_label_bag'):
            self.assertIn(self.env.ref(xmlid).id, ids)

    def test_uninstall_restores_saved_groups(self):
        param = self.env['ir.config_parameter'].sudo()
        old_group = self.env.ref('stock.group_stock_user')
        original_name = {'en_US': 'Repairs', 'es_ES': 'Reparaciones'}
        param.set_param('rms_repair_sat.original_name.repair.menu_repair_order', json.dumps(original_name))
        for xmlid in _TARGETS:
            param.set_param('rms_repair_sat.original_groups.' + xmlid, json.dumps([old_group.id]))
        uninstall_hook(self.env)
        for xmlid in _TARGETS:
            self.assertEqual(self.env.ref(xmlid).group_ids, old_group)
        menu = self.env.ref('repair.menu_repair_order')
        self.env.cr.execute('SELECT name FROM ir_ui_menu WHERE id = %s', [menu.id])
        self.assertEqual(self.env.cr.fetchone()[0], original_name)
