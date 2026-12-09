# Depósito de venta RMS · aplicación en una base (rms-contabilidad). IDEMPOTENTE. SIMULACIÓN por defecto: sin APPLY=1 hace rollback.
# Antes: instalar/actualizar el módulo rms_stock_deposit_sale (parte del despliegue, no de este script).
# Uso (odoo shell de la base): APPLY=1 CLIENTES="vat1,vat2" odoo shell -d <bd> < aplicar.py
#   - Por cada sociedad con almacén (RMS PROAUDIO, ET, RJB...): ubicación «Depósitos en clientes» + tipos DEP/ENV, DEP/VUE, DEP/VTA.
#   - CLIENTES (opcional, coma): NIF o nombre exacto de clientes a dar de alta (ubicación + ruta + regla) en SOCIEDADES (por defecto todas).
#   - SOCIEDADES (opcional, coma): nombres (ilike) de las sociedades donde dar de alta a esos clientes.
# NO toca permisos (ver permisos_deposito.py) ni políticas de facturación de productos.
import os
APPLY = bool(os.environ.get('APPLY'))
env = env(user=1)
if not env['ir.module.module'].search([('name', '=', 'rms_stock_deposit_sale'), ('state', '=', 'installed')]):
    raise SystemExit('FALTA instalar el módulo rms_stock_deposit_sale (despliegue). No se hace nada.')
cambios = 0
companies = env['res.company'].search([]).filtered(lambda c: env['stock.warehouse'].search_count([('company_id', '=', c.id)]))
for company in companies:
    env2 = env(context=dict(env.context, allowed_company_ids=company.ids))
    wh = env2['stock.warehouse']._rms_deposit_warehouse(company)
    antes = env2['stock.picking.type'].with_context(active_test=False).search_count(
        [('warehouse_id', '=', wh.id), ('rms_deposit_kind', '!=', False)])
    root_antes = bool(env2['stock.location'].search([('rms_customer_deposit', '=', True), ('company_id', '=', company.id)]))
    types = wh._rms_deposit_setup()
    nuevos = len(types) - antes
    cambios += nuevos + (0 if root_antes else 1)
    print('%s %s · almacén %s · ubicación raíz %s · tipos %s' % (
        'CAMBIO' if (nuevos or not root_antes) else 'SIN CAMBIOS', company.name, wh.code,
        'existe' if root_antes else 'CREADA', ', '.join('%s=%s' % (k, t.sequence_code) for k, t in types.items())))
claves = [c.strip() for c in os.environ.get('CLIENTES', '').split(',') if c.strip()]
filtro = [c.strip() for c in os.environ.get('SOCIEDADES', '').split(',') if c.strip()]
cias = companies.filtered(lambda c: not filtro or any(f.lower() in c.name.lower() for f in filtro))
for clave in claves:
    partners = env['res.partner'].search(['|', ('vat', '=', clave), ('name', '=', clave), ('parent_id', '=', False)])
    if len(partners) != 1:
        print('AVISO cliente «%s»: %d coincidencias, se omite' % (clave, len(partners)))
        continue
    for company in cias:
        wh = env['stock.warehouse']._rms_deposit_warehouse(company)
        loc, route, creado = env['res.partner']._rms_deposit_setup_partner(partners, company, wh)
        cambios += int(creado)
        print('%s depósito %s en %s: %s · ruta %s' % ('CAMBIO' if creado else 'SIN CAMBIOS', partners.name, company.name, loc.complete_name, route.name))
print('RESUMEN cambios=%d modo=%s' % (cambios, 'APPLY' if APPLY else 'SIMULACION'))
if APPLY:
    env.cr.commit()
else:
    env.cr.rollback()
