# Prueba real con el uid de María (todo en rollback). Imprime OK/FAIL por comprobación.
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
    except Exception:
        ok = False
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
    assert e['stock.quant'].with_context(inventory_mode=True).search([('product_id', '=', NONE), ('location_id', '=', src.id)]).quantity == 77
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
def borra_lote():
    l = env['stock.lot'].sudo().create({'name': 'ZZ-DEL', 'product_id': SQ.product_id.id, 'company_id': 1})
    e['stock.lot'].browse(l.id).unlink()
intenta('borrar nº de serie (stock.lot unlink)', borra_lote, True)  # INFO: stock_user lo permite (ver informe)
vis = e['ir.ui.menu']._visible_menu_ids()
chk('NO ve Inventario/Reporting ni Configuration (solo manager)', not any(env.ref(x).id in vis for x in ('stock.menu_stock_config_settings', 'stock.menu_warehouse_report')))
print('RESUMEN fallos=%d' % fails)
env.cr.rollback()
