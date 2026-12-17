"""Conserva los grupos personalizados antes de ocultar los accesos estándar."""
import json

_TARGETS = (
    'repair.menu_repair_order', 'repair.repair_order_menu',
    'repair.repair_menu_reporting', 'repair.repair_menu_config',
    'repair.action_report_repair_order',
)
_PREFIX = 'rms_repair_sat.original_groups.'
_NAME_KEY = 'rms_repair_sat.original_name.repair.menu_repair_order'


def pre_init_hook(env):
    params = env['ir.config_parameter'].sudo()
    for xmlid in _TARGETS:
        record = env.ref(xmlid, raise_if_not_found=False)
        if record and params.get_param(_PREFIX + xmlid, default=None) is None:
            params.set_param(_PREFIX + xmlid, json.dumps(record.group_ids.ids))
    root = env.ref('repair.menu_repair_order', raise_if_not_found=False)
    if root and params.get_param(_NAME_KEY, default=None) is None:
        env.cr.execute('SELECT name FROM ir_ui_menu WHERE id = %s', [root.id])
        params.set_param(_NAME_KEY, json.dumps(env.cr.fetchone()[0]))


def uninstall_hook(env):
    params = env['ir.config_parameter'].sudo()
    for xmlid in _TARGETS:
        key = _PREFIX + xmlid
        saved = params.get_param(key, default=None)
        record = env.ref(xmlid, raise_if_not_found=False)
        if saved is not None and record:
            group_ids = env['res.groups'].browse(json.loads(saved)).exists().ids
            record.write({'group_ids': [(6, 0, group_ids)]})
        params.search([('key', '=', key)]).unlink()
    saved_name = params.get_param(_NAME_KEY, default=None)
    root = env.ref('repair.menu_repair_order', raise_if_not_found=False)
    if saved_name is not None and root:
        env.cr.execute('UPDATE ir_ui_menu SET name = %s::jsonb WHERE id = %s',
                       [saved_name, root.id])
        root.invalidate_recordset(['name'])
    params.search([('key', '=', _NAME_KEY)]).unlink()
