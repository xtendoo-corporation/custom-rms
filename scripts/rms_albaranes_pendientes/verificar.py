"""RMS · tarea 6 (albaranes pendientes de facturar): comprobación de SOLO LECTURA como el usuario indicado.

    [USER=login] odoo shell -d <bd> --no-http < verificar.py      (por defecto sandra@rmsproaudio.com)
Imprime PASS/FAIL por comprobación. No escribe nada (rollback final).
"""
import ast
import os

LOGIN = os.environ.get('USER', 'sandra@rmsproaudio.com')
u = env['res.users'].with_context(active_test=False).search([('login', '=', LOGIN)], limit=1)
assert u, 'usuario no encontrado: %s' % LOGIN
e = env(user=u.id, context=dict(env.context, allowed_company_ids=u.company_ids.ids))
res = []


def check(label, ok, extra=''):
    res.append(ok)
    print('## %s %s %s' % ('PASS' if ok else 'FAIL', label, extra))


check('usuario %s: exportar (base.group_allow_export)' % LOGIN, u.has_group('base.group_allow_export'))
vis = e['ir.ui.menu']._visible_menu_ids(debug=False)
check('menú Ventas › Para facturar › Pedidos a facturar visible', env.ref('sale.menu_sale_order_invoice').id in vis)
act = env.ref('sale.action_orders_to_invoice')
orders = e['sale.order'].search(ast.literal_eval(act.domain))
check('pedidos a facturar legibles', True, '(%d)' % len(orders))
try:
    tpl = e['ir.exports'].search([('name', '=', 'Excel sin facturar lunes'), ('resource', '=', 'sale.order')])
    check('plantilla «Excel sin facturar lunes» visible', bool(tpl), '(%d campos)' % len(tpl.export_fields))
except Exception as ex:
    check('plantilla de exportación legible', False, str(ex).splitlines()[0])
try:
    r = orders[:3].export_data(['name', 'partner_id', 'invoice_status', 'order_line/product_id', 'order_line/product_uom_qty'])
    check('export_data de pedidos a facturar', True, '(%d filas)' % len(r['datas']))
except Exception as ex:
    check('export_data de pedidos a facturar', False, str(ex).splitlines()[0])
can_stock_menu = env.ref('stock.menu_stock_root').id in vis
fl = env['ir.filters'].sudo().search([('name', '=', 'Entregas pendientes de facturar'), ('model_id', '=', 'stock.picking')])
print('## INFO menú Inventario visible: %s · filtro de Traslados existe: %s' % (can_stock_menu, bool(fl)))
if fl and e['stock.picking'].has_access('read'):
    n = e['stock.picking'].search_count(ast.literal_eval(fl.domain))
    print('## INFO entregas hechas con pedido pendiente de facturar: %d' % n)
print('## RESULTADO %s' % ('OK' if all(res) else 'FALLOS: %d' % res.count(False)))
env.cr.rollback()
