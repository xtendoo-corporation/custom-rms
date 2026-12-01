"""#29 Traspasos de productos entre almacenes: prueba de punta a punta (con ROLLBACK; no deja datos).
    docker exec -i odoo_19-odoo-1 odoo shell -d <bd> --no-http < verificar_traspasos.py
Usuario de prueba: María Carballar (m.carballar@...). Mide qué permisos hacen falta.
"""
from odoo.exceptions import AccessError, UserError, ValidationError

maria = env['res.users'].search([('login', 'ilike', 'carballar')], limit=1)
Company = env['res.company'].browse(1)
res = []


def check(name, ok, info=''):
    ok = bool(ok)
    res.append(ok)
    print('%s %s %s' % ('OK  ' if ok else 'FALLO', name, info))


def qty(env_, prod, loc, lot=None):
    d = [('product_id', '=', prod.id), ('location_id', '=', loc.id)]
    if lot:
        d.append(('lot_id', '=', lot.id))
    return sum(env_['stock.quant'].sudo().search(d).mapped('quantity'))


ctx = dict(lang='es_ES', allowed_company_ids=[1])
envM = env(user=maria.id, context=ctx)
src = env['stock.location'].search([('complete_name', '=', 'RMS1/Stock')], limit=1)
dst = env['stock.location'].search([('complete_name', '=', 'RMS7/Stock')], limit=1)
pt = env['stock.picking.type'].search([('warehouse_id.code', '=', 'RMS1'), ('code', '=', 'internal')], limit=1)
P = env['product.product']
prod = P.search([('default_code', '=', 'LS-MON8')], limit=1)           # sin seguimiento, stock en RMS1
sprod = P.search([('default_code', '=', '09.297.001.07')], limit=1)      # con nº de serie
check('datos: productos con stock en RMS1', qty(env, prod, src) >= 2 and qty(env, sprod, src) >= 2,
      '%s=%s, %s=%s' % (prod.default_code, qty(env, prod, src), sprod.default_code, qty(env, sprod, src)))

vals = {'picking_type_id': pt.id, 'location_id': src.id, 'location_dest_id': dst.id, 'company_id': 1}

# 1) Permisos de María tal cual están hoy (NO se añade ningún grupo): Compras/Usuario + Facturación + rol.
check('María hoy no tiene grupo de inventario (solo Compras/Facturación)', not envM.user.has_group('stock.group_stock_user'))
check('María puede crear traspasos (ACL stock.picking de Compras/Usuario)', envM['stock.picking'].has_access('create'))
check('María puede crear/escribir stock.lot (ACL access_stock_lot_rms_compras; no se toca)', envM['stock.lot'].has_access('create'))

# 2a) producto sin seguimiento: crear, confirmar, reservar, validar, como María
q0s, q0d = qty(env, prod, src), qty(env, prod, dst)
pk = envM['stock.picking'].create(dict(vals, move_ids=[(0, 0, {
    'product_id': prod.id, 'product_uom_qty': 2, 'product_uom': prod.uom_id.id, 'location_id': src.id,
    'location_dest_id': dst.id, 'company_id': 1})]))
pk.action_confirm()
pk.action_assign()
check('2a traspaso sin seguimiento: reservado (assigned)', pk.state == 'assigned', pk.state)
pk.move_ids.move_line_ids.write({'quantity': 2})
pk.move_ids.picked = True
r = pk.button_validate()
check('2a validado como María', pk.state == 'done' and r is True, '%s %s' % (pk.name, pk.state))
check('2a stock origen -2 / destino +2', qty(env, prod, src) == q0s - 2 and qty(env, prod, dst) == q0d + 2,
      '%s->%s / %s->%s' % (q0s, qty(env, prod, src), q0d, qty(env, prod, dst)))

# 2b) producto con nº de serie: hay que indicar los series; María los elige entre los existentes
lots = env['stock.quant'].search([('product_id', '=', sprod.id), ('location_id', '=', src.id), ('quantity', '>', 0)]).mapped('lot_id')[:2]
pk2 = envM['stock.picking'].create(dict(vals, move_ids=[(0, 0, {
    'product_id': sprod.id, 'product_uom_qty': 2, 'product_uom': sprod.uom_id.id, 'location_id': src.id,
    'location_dest_id': dst.id, 'company_id': 1})]))
pk2.action_confirm()
pk2.action_assign()
check('2b traspaso con series: reservado y series asignados solos', pk2.state == 'assigned'
      and len(pk2.move_ids.move_line_ids.lot_id) == 2, pk2.move_ids.move_line_ids.lot_id.mapped('name'))
pk2.move_ids.picked = True
pk2.button_validate()
check('2b validado como María', pk2.state == 'done', pk2.state)
serials = pk2.move_ids.move_line_ids.lot_id
check('2b series ahora en RMS7/Stock y no en RMS1/Stock',
      all(qty(env, sprod, dst, l) == 1 and qty(env, sprod, src, l) == 0 for l in serials), serials.mapped('name'))
# trazabilidad del serie: origen->destino
ml = env['stock.move.line'].search([('lot_id', '=', serials[0].id), ('state', '=', 'done')], order='id desc', limit=1)
check('2b trazabilidad: movimiento RMS1/Stock -> RMS7/Stock', ml.location_id == src and ml.location_dest_id == dst)

# 2c) sin contabilidad: traspaso entre ubicaciones internas no genera asientos
check('2c traspaso interno sin asientos contables', not (pk | pk2).move_ids.account_move_id,
      (pk | pk2).move_ids.account_move_id.mapped('name'))

# 3) Deshacer: María NO puede usar el asistente «Devolver» (stock.return.picking exige Inventario/Usuario);
#    el camino con sus permisos es un traspaso inverso (RMS7/Stock -> RMS1/Stock).
try:
    envM['stock.return.picking'].with_context(active_id=pk.id, active_model='stock.picking').create({'picking_id': pk.id})
    check('3 asistente Devolver sin grupo Inventario -> AccessError', False)
except AccessError:
    check('3 asistente Devolver sin grupo Inventario -> AccessError (hay que hacer traspaso inverso)', True)
inv = envM['stock.picking'].create({'picking_type_id': env['stock.picking.type'].search([('warehouse_id.code', '=', 'RMS7'), ('code', '=', 'internal')], limit=1).id,
    'location_id': dst.id, 'location_dest_id': src.id, 'company_id': 1, 'move_ids': [(0, 0, {
        'product_id': prod.id, 'product_uom_qty': 2, 'product_uom': prod.uom_id.id, 'location_id': dst.id,
        'location_dest_id': src.id, 'company_id': 1})]})
inv.action_confirm()
inv.action_assign()
inv.move_ids.picked = True
inv.button_validate()
check('3 traspaso inverso RMS7 -> RMS1 validado y el stock vuelve al inicio', inv.state == 'done' and qty(env, prod, src) == q0s and qty(env, prod, dst) == q0d, inv.name)

# 4) validaciones: más cantidad de la disponible no permite validar sin crear negativo (aviso estándar)
pk3 = envM['stock.picking'].create(dict(vals, move_ids=[(0, 0, {
    'product_id': prod.id, 'product_uom_qty': 999, 'product_uom': prod.uom_id.id, 'location_id': src.id,
    'location_dest_id': dst.id, 'company_id': 1})]))
pk3.action_confirm()
pk3.action_assign()
check('4 cantidad > stock: queda en espera/parcial, no se reserva todo', pk3.state in ('confirmed', 'assigned') and
      sum(pk3.move_ids.move_line_ids.mapped('quantity')) < 999, pk3.state)

# 5) entre sociedades: Odoo lo bloquea (cada sociedad tiene sus almacenes; "no company crossover")
dst_et = env['stock.location'].search([('complete_name', '=', 'ET1/Stock')], limit=1)
try:
    with env.cr.savepoint():
        p = env['stock.picking'].create(dict(vals, location_dest_id=dst_et.id, move_ids=[(0, 0, {
            'product_id': prod.id, 'product_uom_qty': 1, 'product_uom': prod.uom_id.id, 'location_id': src.id,
            'location_dest_id': dst_et.id, 'company_id': 1})]))
        p.action_confirm()
        p.flush_recordset()
    check('5 traspaso RMS -> otra sociedad (ET1) bloqueado', False)
except (UserError, ValidationError, AccessError) as e:
    check('5 traspaso RMS -> otra sociedad (ET1) bloqueado (no company crossover)', True, str(e)[:60].replace('\n', ' '))

print('RESULTADO: %s (%d/%d)' % ('TODO OK' if all(res) else 'HAY FALLOS', sum(res), len(res)))
env.cr.rollback()
