"""C · Clientes NO importados que tienen cartera (hoy: Genís Sabaté Canchado, subcuenta 430003213) -> res.partner.
Idempotente, nunca borra ni modifica contactos existentes. `odoo shell -d BD < customers.py` (ver run_customers.sh).
Datos tal como vienen en el plan de cuentas de Sage (CSV INFORME): nombre, NIF, dirección, CP, población, provincia, email.
Empareja por xmlid sage_mig.rmsetrjb_cliente_<código>, luego por NIF (cualquier contacto, activo o archivado); si existe NO lo toca.
Variables: SAGE_CUSTOMERS (códigos separados por coma), SAGE_PLAN (CSV INFORME), SAGE_OUT (informe), APPLY.
"""
import csv, os, re

APPLY = os.environ.get('APPLY') == '1'
CODES = [c.strip() for c in os.environ['SAGE_CUSTOMERS'].split(',') if c.strip()]
PLAN = os.environ['SAGE_PLAN']
OUT = os.environ.get('SAGE_OUT', '/tmp/c_customers.csv')
Data = env['ir.model.data'].sudo()
P = env['res.partner'].with_context(active_test=False)
plan = {}
it = csv.reader(open(PLAN, encoding='utf-8'))
next(it)
for r in it:
    if r and r[0].strip() in CODES:
        plan[r[0].strip()] = [x.strip() for x in r]
rows = []
for code in CODES:
    r = plan.get(code)
    if not r:
        rows.append([code, 'ERROR', 'no está en el plan']); continue
    name, nif, addr, cp, city, prov, mail = r[1], r[2], r[9], r[10], r[11], r[12], r[13]
    name = ' '.join(name.split())
    xname = 'rmsetrjb_cliente_' + code
    imd = Data.search([('module', '=', 'sage_mig'), ('model', '=', 'res.partner'), ('name', '=', xname)], limit=1)
    p = P.browse(imd.res_id).exists() if imd else P
    how = 'xmlid'
    if not p and nif:
        n = re.sub(r'[^A-Z0-9]', '', nif.upper())
        p = P.search([('vat', 'in', [n, 'ES' + n])], limit=1); how = 'nif'
    if p:
        if not imd:
            Data.create({'module': 'sage_mig', 'name': xname, 'model': 'res.partner', 'res_id': p.id, 'noupdate': True})
        rows.append([code, 'unchanged' if how == 'xmlid' else 'enlazado', '%s id=%s' % (how, p.id)]); continue
    state = env['res.country.state'].search([('country_id', '=', env.ref('base.es').id), ('name', 'ilike', prov)], limit=1) if prov else False
    vals = {'name': name.title() if name.isupper() else name, 'vat': re.sub(r'[^A-Z0-9]', '', nif.upper()), 'is_company': False,
            'street': addr, 'zip': cp, 'city': city.title(), 'state_id': state.id if state else False,
            'country_id': env.ref('base.es').id, 'email': mail or False, 'ref': code, 'customer_rank': 1, 'company_id': False}
    p = env['res.partner'].with_context(no_vat_validation=True).create(vals)
    Data.create({'module': 'sage_mig', 'name': xname, 'model': 'res.partner', 'res_id': p.id, 'noupdate': True})
    rows.append([code, 'created', 'id=%s %s' % (p.id, vals['name'])])
with open(OUT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['codigo', 'accion', 'detalle']] + rows)
for r in rows:
    print('RESULT', r)
if APPLY:
    env.cr.commit(); print('COMMITTED')
else:
    env.cr.rollback(); print('ROLLBACK')
