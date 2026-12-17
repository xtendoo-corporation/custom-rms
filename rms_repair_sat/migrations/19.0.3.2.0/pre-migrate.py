"""Conservar los accesos y el nombre anteriores a la actualización."""
import json
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    params = env['ir.config_parameter'].sudo()
    for xmlid in ('repair.repair_order_menu', 'repair.repair_menu_reporting',
                  'repair.repair_menu_config'):
        key = 'rms_repair_sat.original_groups.' + xmlid
        record = env.ref(xmlid, raise_if_not_found=False)
        if record and params.get_param(key, default=None) is None:
            params.set_param(key, json.dumps(record.group_ids.ids))
    key = 'rms_repair_sat.original_name.repair.menu_repair_order'
    root = env.ref('repair.menu_repair_order', raise_if_not_found=False)
    if root and params.get_param(key, default=None) is None:
        cr.execute('SELECT name FROM ir_ui_menu WHERE id = %s', [root.id])
        params.set_param(key, json.dumps(cr.fetchone()[0]))
