# Prueba real con el uid de María (todo en rollback). Imprime OK/FAIL por comprobación.
from odoo.tools.safe_eval import safe_eval
def safe_eval_dom(d):
    return safe_eval(d, {'uid': 1}) if d and d.strip() not in ('', 'False') else []
U = env['res.users'].search([('login', '=', 'm.carballar@rmsproaudio.com')]).id
e = env(user=U, context={'allowed_company_ids': [1], 'lang': 'es_ES'})
fails = 0
def chk(label, cond):
    global fails
    print(('OK   ' if cond else 'FAIL ') + label)
    fails += (not cond)
def intenta(label, fn, debe_pasar=True):
    sp = env.cr.savepoint()
    try:
        fn(); ok = True
    except Exception as ex:
        ok = False; print('INFO', label, '->', repr(ex)[:150])
    finally:
        sp.rollback(); env.invalidate_all()
    chk(label + (' (permitido)' if debe_pasar else ' (denegado)'), ok == debe_pasar)
user = env['res.users'].browse(U)
chk('grupos: Inventario/Usuario', env.ref('stock.group_stock_user') in user.group_ids)
chk('grupos: Logística - Acceso Inventario', env.ref('custom.logistica_inventario') in user.group_ids)
chk('grupos: NO Inventario/Administrador', env.ref('stock.group_stock_manager') not in user.group_ids)
chk('grupos: NO administrador (system)', env.ref('base.group_system') not in user.group_ids)
chk('menú Inventario visible', env.ref('stock.menu_stock_root').id in e['ir.ui.menu']._visible_menu_ids())
src = e['stock.location'].search([('complete_name', '=', 'RMS1/Stock')], limit=1)
dst = e['stock.location'].search([('complete_name', '=', 'RMS7/Stock')], limit=1)
def traspaso(prod, lot=None):
    def f():
        p = e['stock.picking'].create({'picking_type_id': 7, 'location_id': src.id, 'location_dest_id': dst.id,
            'move_ids': [(0, 0, {'product_id': prod, 'product_uom_qty': 1, 'location_id': src.id, 'location_dest_id': dst.id})]})
        p.action_confirm(); p.action_assign()
        if lot:
            ml = p.move_line_ids
            if ml: ml.write({'lot_id': lot, 'quantity': 1})
            else: e['stock.move.line'].create({'move_id': p.move_ids.id, 'product_id': prod, 'lot_id': lot, 'quantity': 1, 'location_id': src.id, 'location_dest_id': dst.id, 'picking_id': p.id})
        else:
            p.move_ids.quantity = 1
        p.move_ids.picked = True
        p.button_validate()
        assert p.state == 'done', p.state
    return f
NONE = e['stock.quant'].sudo().search([('product_id.tracking', '=', 'none'), ('location_id', '=', src.id), ('quantity', '>', 1)], limit=1).product_id.id
SQ = e['stock.quant'].sudo().search([('product_id.tracking', '=', 'serial'), ('location_id', '=', src.id), ('lot_id', '!=', False), ('quantity', '>', 0)], limit=1)
intenta('traspaso entre almacenes SIN serie: crear y validar', traspaso(NONE))
intenta('traspaso entre almacenes CON serie: crear y validar', traspaso(SQ.product_id.id, SQ.lot_id.id))
def ajuste():
    q = e['stock.quant'].with_context(inventory_mode=True).create({'product_id': NONE, 'location_id': src.id, 'inventory_quantity': 77})
    q.action_apply_inventory()
    assert sum(e['stock.quant'].with_context(inventory_mode=True).search([('product_id', '=', NONE), ('location_id', '=', src.id), ('lot_id', '=', False)]).mapped('quantity')) == 77
intenta('regularización: ajuste de stock aplicado', ajuste)
def ajuste_serie():
    lot = e['stock.lot'].create({'name': 'ZZ-VERIF', 'product_id': SQ.product_id.id, 'company_id': 1})
    e['stock.quant'].with_context(inventory_mode=True).create({'product_id': SQ.product_id.id, 'location_id': src.id, 'lot_id': lot.id, 'inventory_quantity': 1}).action_apply_inventory()
intenta('regularización: entrada de producto con serie nueva', ajuste_serie)
# Lo que NO debe poder
intenta('configurar almacén', lambda: e['stock.warehouse'].browse(1).write({'name': 'zz'}), False)
intenta('crear ubicación', lambda: e['stock.location'].create({'name': 'zz', 'location_id': 1}), False)
intenta('editar ficha de producto', lambda: e['product.template'].browse(e['product.product'].browse(NONE).product_tmpl_id.id).write({'name': 'zz'}), False)
intenta('categoría de producto (valoración)', lambda: e['product.category'].search([], limit=1).write({'name': 'zz'}), False)
intenta('ajustes de Inventario (res.config.settings)', lambda: e['res.config.settings'].create({}).execute(), False)
def lote_crear_modificar():
    l = e['stock.lot'].create({'name': 'ZZ-CM', 'product_id': SQ.product_id.id, 'company_id': 1})
    l.write({'name': 'ZZ-CM2', 'ref': 'x'})
    assert l.name == 'ZZ-CM2'
intenta('stock.lot: crear y modificar', lote_crear_modificar)
def borra_lote_nuevo():
    l = e['stock.lot'].create({'name': 'ZZ-DEL', 'product_id': SQ.product_id.id, 'company_id': 1})
    l.unlink()
intenta('stock.lot: borrar un lote que ella misma creó', borra_lote_nuevo, False)
def borra_lote_ajeno():
    e['stock.lot'].search([('quant_ids', '=', False)], limit=1).unlink()
intenta('stock.lot: borrar un lote existente sin stock', borra_lote_ajeno, False)
def borra_lote_manager():
    l = env['stock.lot'].sudo().create({'name': 'ZZ-DEL2', 'product_id': SQ.product_id.id, 'company_id': 1})
    l.with_user(env['res.users'].sudo().search([('group_ids', 'in', env.ref('stock.group_stock_manager').id), ('share', '=', False)], limit=1)).unlink()
intenta('stock.lot: un Inventario/Administrador SÍ puede borrar', borra_lote_manager)
chk('grupos: RMS - Consulta de configuración', env.ref('rms_config_consulta.group_rms_config_consulta') in user.group_ids)
chk('grupos: NO Facturación/Administrador', env.ref('account.group_account_manager') not in user.group_ids)
chk('grupos: NO Access Rights (erp_manager)', env.ref('base.group_erp_manager') not in user.group_ids)
vis0 = e['ir.ui.menu']._visible_menu_ids()
for x in ('base.menu_administration', 'base.menu_action_res_company_form', 'account.menu_finance_configuration', 'account.menu_action_account_form', 'account.menu_action_account_journal_form', 'account.menu_action_payment_term_form', 'account.account_analytic_def_account', 'account.menu_action_account_payment_mode_form' if env.ref('account.menu_action_account_payment_mode_form', raise_if_not_found=False) else 'account.menu_finance_configuration'):
    chk('menú visible: ' + x, env.ref(x).id in vis0)
chk('menú NO visible: Ajustes › Ajustes generales', env.ref('base.menu_config').id not in vis0 if env.ref('base.menu_config', raise_if_not_found=False) else True)
chk('menú NO visible: Facturación › Configuración › Ajustes', env.ref('account.menu_account_config').id not in vis0)
intenta('escribir en un diario', lambda: e['account.journal'].search([], limit=1).write({'name': 'zz'}), False)
intenta('escribir en la compañía (SII)', lambda: e['res.company'].browse(1).write({'name': 'zz'}), False)
intenta('escribir en plan contable', lambda: e['account.account'].search([], limit=1).write({'name': 'zz'}), False)
intenta('escribir en condiciones de pago', lambda: e['account.payment.term'].search([], limit=1).write({'name': 'zz'}), False)
intenta('crear usuario', lambda: e['res.users'].create({'name': 'zz', 'login': 'zz@zz.zz'}), False)
intenta('dar grupos a su propio usuario', lambda: user.with_user(U).write({'group_ids': [(4, env.ref('base.group_system').id)]}), False)
ctx_all = dict(e.context, allowed_company_ids=env['res.company'].sudo().search([]).ids)
ee = env(user=U, context=ctx_all)
chk('calendario fiscal: sigue los proyectos', len(ee['project.project'].search([('name', 'ilike', 'Calendario fiscal')])) >= 7)
n = ee['project.task'].search_count([('project_id.name', 'ilike', 'Calendario fiscal')])
chk('calendario fiscal: ve tareas (%d)' % n, n >= 78)
vis = e['ir.ui.menu']._visible_menu_ids()
# Inventario › Informes: lectura sí, administración/valoración no
chk('menú Inventario › Informes visible', env.ref('stock.menu_warehouse_report').id in vis)
for x in ('stock.menu_product_stock', 'stock.stock_move_line_menu', 'stock.stock_move_menu'):
    mnu = env.ref(x)
    chk('menú visible: ' + x, mnu.id in vis)
    act = mnu.action
    cnt = e[act.res_model].search_count(safe_eval_dom(act.domain)) if act._name == 'ir.actions.act_window' else -1
    chk('informe abre y lee (%s): %s registros' % (act.res_model, cnt), cnt >= 0)
chk('NO ve Inventario › Configuración › Ajustes', env.ref('stock.menu_stock_config_settings').id not in vis)
print('RESUMEN fallos=%d' % fails)
env.cr.rollback()
