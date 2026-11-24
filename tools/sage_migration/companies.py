"""A · Sociedades de SOLO CONTABILIDAD (Meyer Sound España, Europe Check, ESAMA, ATA, Pyme Coaching) -> res.company.
Idempotente, nunca borra. `odoo shell -d BD < companies.py` (ver run_companies.sh). Sin APPLY=1 simula y hace rollback.

Qué hace por sociedad (xmlid sage_mig.company_<clave>):
  * crea la compañía (país ES, EUR) si no existe (por xmlid o por nombre exacto) y carga el plan l10n_es (SAGE_TEMPLATE o el de la tabla);
  * SIN ventas ni compras: archiva los diarios de venta y compra y el almacén que Odoo crea solo; no se crean series, plazos,
    modos de pago ni propiedades comerciales. Quedan: diarios general y banco, impuestos y plan contable (para asientos y apertura);
  * da acceso a la compañía al usuario admin (para verla en local);
  * NIF vacío (SOCIEDADES.xlsx no lo trae): se informa como duda para Jorge.
Variables: SAGE_SOCIEDADES (csv `;` con clave;nombre;plan_sage;plantilla), SAGE_OUT (informe), APPLY.
"""
import csv, os, collections

APPLY = os.environ.get('APPLY') == '1'
SRC = os.environ['SAGE_SOCIEDADES']
OUT = os.environ.get('SAGE_OUT', '/tmp/a_companies.csv')
Data = env['ir.model.data'].sudo()
cnt = collections.Counter()
rows = []
es, eur = env.ref('base.es'), env.ref('base.EUR')
admin = env.ref('base.user_admin')


def xid(name, model='res.company'):
    d = Data.search([('module', '=', 'sage_mig'), ('name', '=', name), ('model', '=', model)], limit=1)
    return env[model].browse(d.res_id).exists() if d else env[model]


for r in csv.DictReader(open(SRC, encoding='utf-8'), delimiter=';'):
    key, name, tpl = r['clave'], r['nombre'], r['plantilla']
    c = xid('company_' + key)
    if not c:
        c = env['res.company'].with_context(active_test=False).search([('name', '=', name)], limit=1)
        if c:
            Data.create({'module': 'sage_mig', 'name': 'company_' + key, 'model': 'res.company', 'res_id': c.id, 'noupdate': True})
            cnt['enlazada'] += 1
    if not c:
        # chart_template_load: evita que Odoo cargue por su cuenta (al confirmar) la plantilla «adivinada» (es_pymes) y pise la elegida
        c = env['res.company'].with_context(chart_template_load=True).create({'name': name, 'country_id': es.id, 'currency_id': eur.id})
        Data.create({'module': 'sage_mig', 'name': 'company_' + key, 'model': 'res.company', 'res_id': c.id, 'noupdate': True})
        cnt['creada'] += 1
        rows.append([key, c.id, 'CREATE', name, ''])
    if not c.chart_template:
        env['account.chart.template'].with_company(c).try_loading(tpl, company=c, install_demo=False)
        cnt['plan_cargado'] += 1
        rows.append([key, c.id, 'CHART', tpl, ''])
    # sin ventas ni compras
    for j in env['account.journal'].with_company(c).search([('company_id', '=', c.id), ('type', 'in', ('sale', 'purchase')),
                                                            ('active', '=', True)]):
        j.active = False
        cnt['diario_venta_compra_archivado'] += 1
        rows.append([key, c.id, 'ARCHIVE_JOURNAL', j.name, j.type])
    if 'stock.warehouse' in env:
        for w in env['stock.warehouse'].with_context(active_test=False).search([('company_id', '=', c.id), ('active', '=', True)]):
            w.active = False
            cnt['almacen_archivado'] += 1
            rows.append([key, c.id, 'ARCHIVE_WAREHOUSE', w.name, ''])
    if c not in admin.company_ids:
        admin.write({'company_ids': [(4, c.id)]})
        cnt['acceso_admin'] += 1
    if not c.vat:
        rows.append([key, c.id, 'DUDA', name, 'NIF/CIF de la sociedad no consta en SOCIEDADES.xlsx'])
    print('RESULT %s company=%s name=%s chart=%s cuentas=%d diarios=%s' % (
        key, c.id, c.name, c.chart_template, env['account.account'].with_company(c).search_count([('company_ids', 'in', c.id)]),
        sorted(env['account.journal'].with_company(c).search([('company_id', '=', c.id)]).mapped('type'))))
print('COUNT', dict(cnt))
with open(OUT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['clave', 'company_id', 'accion', 'detalle', 'nota']] + rows)
print('DETAIL %s' % OUT)
if APPLY:
    env.cr.commit(); print('COMMITTED')
else:
    env.cr.rollback(); print('ROLLBACK (simulación; APPLY=1 para aplicar)')
