# Idempotente. María Carballar (m.carballar@rmsproaudio.com): + Inventario/Usuario + «Logística - Acceso Inventario».
# NO se toca stock.lot ni stock_manager. Sin APPLY=1 hace rollback (simulación).
import os
LOGIN = 'm.carballar@rmsproaudio.com'
ADD = ['stock.group_stock_user', 'custom.logistica_inventario']
u = env['res.users'].search([('login', '=', LOGIN)])
assert len(u) == 1, 'usuario no encontrado'
cambios = 0
for xid in ADD:
    g = env.ref(xid)
    if g in u.group_ids:
        print('SIN CAMBIOS ya tiene', xid)
    else:
        u.write({'group_ids': [(4, g.id)]}); cambios += 1
        print('CAMBIO añadido', xid)
print('RESUMEN cambios=%d modo=%s' % (cambios, 'APPLY' if os.environ.get('APPLY') else 'SIMULACION'))
if os.environ.get('APPLY'):
    env.cr.commit()
else:
    env.cr.rollback()
