# Permiso «Gestionar flujos push y pull» (stock.group_adv_location: columna «Rutas» en el pedido de venta) para Sandra y logística.
# IDEMPOTENTE, por login. SIMULACIÓN por defecto: sin APPLY=1 hace rollback. NO quita nada a nadie.
# Uso: APPLY=1 LOGINS="otro@x.es,otro2@x.es" odoo shell -d <bd> < permisos_deposito.py   (LOGINS se suma a los de abajo)
import os
LOGINS = ['sandra@rmsproaudio.com'] + [x.strip() for x in os.environ.get('LOGINS', '').split(',') if x.strip()]
GRUPOS = ['stock.group_adv_location']
env = env(user=1)
cambios = 0
for login in dict.fromkeys(LOGINS):
    user = env['res.users'].search([('login', '=', login)])
    if len(user) != 1:
        print('AVISO usuario %s no encontrado, se omite' % login)
        continue
    for xid in GRUPOS:
        grupo = env.ref(xid)
        if grupo in user.group_ids:
            print('SIN CAMBIOS %s ya tiene %s' % (login, xid))
        else:
            user.write({'group_ids': [(4, grupo.id)]})
            cambios += 1
            print('CAMBIO %s: añadido %s' % (login, xid))
# informativo: miembros de «Logística - Acceso Inventario» que aún no lo tienen (para decidir; este script NO los toca)
log = env.ref('custom.logistica_inventario', raise_if_not_found=False)
if log:
    falta = log.user_ids.filtered(lambda u: env.ref('stock.group_adv_location') not in u.group_ids and u.active)
    print('INFO logística sin el permiso (añádelos con LOGINS=): %s' % ', '.join(falta.mapped('login')))
print('RESUMEN cambios=%d modo=%s' % (cambios, 'APPLY' if os.environ.get('APPLY') else 'SIMULACION'))
if os.environ.get('APPLY'):
    env.cr.commit()
else:
    env.cr.rollback()
