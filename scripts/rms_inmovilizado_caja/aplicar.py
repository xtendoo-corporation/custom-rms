"""RMS · inmovilizado (% de amortización), cuenta 600000300 y diarios de caja (570*). IDEMPOTENTE.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK; APPLY=1 aplica). Ver run.sh:
    PCT_CSV=/tmp/porcentajes_inmovilizado.csv APPLY=1 odoo shell -d <bd> --no-http < aplicar.py

1. AMORTIZACIÓN: annual_percentage de cada account.asset.profile = columna H «Porcont» del inmovilizado de Jorge
   (porcentajes_inmovilizado.csv, generado con extraer_porcentajes.py). Perfil sin % en la columna H (terrenos): NO se toca.
   NO se modifican las fichas (account.asset) existentes: ya llevan su propio %.
2. CUENTAS: crea 600000300 «Impuesto al plástico» en las compañías que ya tienen 600000100 (RMS, ET, RJB: mismo plan
   Sage RMS-ET-RJB) y lista dónde falta 600000100. No mueve datos.
3. CAJA: un diario tipo efectivo por cada cuenta 570* con uso (apuntes en Odoo o saldo en Sage); sin uso no se crea.
VISA: sin diario (se llevan contra banco).
"""
import csv
import os

APPLY = bool(os.environ.get('APPLY'))
PCT_CSV = os.environ.get('PCT_CSV', '/tmp/porcentajes_inmovilizado.csv')
CIA_KEY = {1: 'rms', 2: 'et', 3: 'rjb', 4: 'meyer', 5: 'echeck', 6: 'esama', 7: 'ata', 8: 'pyme'}
PLASTICO = {'code': '600000300', 'name': 'Impuesto al plástico', 'account_type': 'expense'}
ARANCEL = '600000100'
# uso en Sage sin apuntes aún en Odoo (plan de cuentas 19-nov: Debe distinto de 0): sociedad -> {cuenta: saldo}
SAGE_USO = {5: {'57000000': 26.21}, 8: {'57000000': 288.81}}
# código de diario por cuenta 570 (≤5 caracteres); el resto de cuentas, si algún día se usan, se añaden aquí
JOURNAL_CODE = {'570000000': 'CAJA', '570000001': 'CMAD', '570000002': 'CDIR', '570000003': 'CUSD',
                '570000004': 'CGBP', '570000999': 'CCUAD', '57000000': 'CAJA', '57000001': 'CAJA2'}

out = []


def log(msg):
    out.append(msg)
    print(msg)


def xid_set(name, rec):
    Imd = env['ir.model.data']
    if not Imd.search([('module', '=', 'sage_mig'), ('name', '=', name)], limit=1):
        Imd.create({'module': 'sage_mig', 'name': name, 'model': rec._name, 'res_id': rec.id, 'noupdate': True})


Account = env['account.account'].with_context(active_test=False, lang='es_ES')
Profile = env['account.asset.profile'].with_context(active_test=False)

# 1. AMORTIZACIÓN ------------------------------------------------------------------------------
# El perfil se identifica por su xmlid sage_mig.<cia>_assetprof_<21x>_<28x original>_<68x> (las cuentas 28x pueden
# haberse normalizado después en Odoo; el xmlid conserva la terna de Sage que usa el Excel).
import re
XID_RE = re.compile(r'_assetprof_(\d+)_([a-z0-9]+)_(\d+)$')
tabla = {}
for r in csv.DictReader(open(PCT_CSV, encoding='utf-8')):
    tabla[(int(r['company_id']), r['cuenta_activo'], r['cuenta_amortizacion'])] = r
usadas = set()
n_set = n_ok = n_skip = n_sinfila = 0
Imd = env['ir.model.data']
for p in Profile.search([], order='company_id,id'):
    cid = p.company_id.id
    imd = Imd.search([('model', '=', 'account.asset.profile'), ('res_id', '=', p.id), ('module', '=', 'sage_mig')], limit=1)
    m = XID_RE.search(imd.name or '')
    row = None
    if m:
        acc, dep = m.group(1), m.group(2)
        row = tabla.get((cid, acc, dep))
        if not row and dep == 'terrenos':
            row = next((v for k, v in tabla.items() if k[0] == cid and k[1] == acc), None)
    if not row:
        n_sinfila += 1
        log('1. PERFIL SIN FILA EN EL EXCEL: cia %s perfil %s «%s» (no se toca)' % (cid, p.id, p.name))
        continue
    usadas.add((int(row['company_id']), row['cuenta_activo'], row['cuenta_amortizacion']))
    if not row['pct_anual']:
        n_skip += 1
        log('1. SIN %% en columna H: cia %s perfil %s «%s» (%s partidas): NO se toca' % (cid, p.id, p.name, row['n_partidas']))
        continue
    pct = float(row['pct_anual'])
    if abs(p.annual_percentage - pct) < 1e-9:
        n_ok += 1
        continue
    old = p.annual_percentage
    p.with_company(p.company_id).annual_percentage = pct
    n_set += 1
    log('1. PERFIL %s cia %s %s/%s: %% anual %g -> %g%s' % (
        p.id, cid, row['cuenta_activo'], row['cuenta_amortizacion'], old, pct,
        ' (otros %% en el Excel: %s)' % row['otros_pct'] if row['otros_pct'] else ''))
huerf = [k for k in tabla if k not in usadas]
log('1. Grupos del Excel sin perfil en Odoo (partidas descartadas en la migración): %d' % len(huerf))
log('1. RESUMEN amortización: %d actualizados, %d ya estaban, %d sin %% (no tocados), %d perfiles sin fila' % (
    n_set, n_ok, n_skip, n_sinfila))

# 2. CUENTAS -------------------------------------------------------------------------------------
for company in env['res.company'].search([], order='id'):
    A = Account.with_company(company)
    has_arancel = A.search([('code', '=', ARANCEL), ('company_ids', 'in', company.id)], limit=1)
    existing = A.search([('code', '=', PLASTICO['code']), ('company_ids', 'in', company.id)], limit=1)
    if not has_arancel:
        log('2. %s (cia %s): NO tiene %s (aranceles); no se crea %s' % (company.name, company.id, ARANCEL, PLASTICO['code']))
        continue
    if existing:
        log('2. %s (cia %s): %s ya existe «%s»' % (company.name, company.id, PLASTICO['code'], existing.name))
        xid_set('%s_acc_%s' % (CIA_KEY[company.id], PLASTICO['code']), existing)
        continue
    acc = A.create(dict(PLASTICO, company_ids=[(6, 0, [company.id])]))
    xid_set('%s_acc_%s' % (CIA_KEY[company.id], PLASTICO['code']), acc)
    log('2. %s (cia %s): CREADA %s «%s» (%s)' % (company.name, company.id, acc.code, acc.name, acc.account_type))

# 3. CAJA ----------------------------------------------------------------------------------------
Journal = env['account.journal'].with_context(lang='es_ES')
for company in env['res.company'].search([], order='id'):
    A = Account.with_company(company)
    for acc in A.search([('code', '=like', '570%'), ('company_ids', 'in', company.id)], order='code'):
        n_ml = env['account.move.line'].search_count([('account_id', '=', acc.id), ('parent_state', '!=', 'cancel')])
        sage = SAGE_USO.get(company.id, {}).get(acc.code)
        tag = 'cia %s %s «%s»' % (company.id, acc.code, acc.name)
        if not (n_ml or sage):
            log('3. SIN USO (no se crea diario): %s' % tag)
            continue
        j = Journal.search([('company_id', '=', company.id), ('default_account_id', '=', acc.id), ('type', '=', 'cash')], limit=1)
        if j:
            log('3. ya existe diario %s para %s' % (j.code, tag))
            xid_set('%s_jrn_%s' % (CIA_KEY[company.id], j.code), j)
            continue
        code = JOURNAL_CODE[acc.code]
        if Journal.search([('company_id', '=', company.id), ('code', '=', code)], limit=1):
            log('3. CONFLICTO: el código %s ya está en uso en la cia %s (%s)' % (code, company.id, tag))
            continue
        j = Journal.create({'name': acc.name.strip().title() if acc.name.strip().isupper() else acc.name.strip(),
                            'code': code, 'type': 'cash', 'company_id': company.id, 'default_account_id': acc.id})
        xid_set('%s_jrn_%s' % (CIA_KEY[company.id], code), j)
        log('3. CREADO diario %s «%s» (efectivo) cia %s sobre %s (apuntes %d, saldo Sage %s)' % (
            j.code, j.name, company.id, acc.code, n_ml, sage or '-'))

if APPLY:
    env.cr.commit()
    log('== APLICADO (commit)')
else:
    env.cr.rollback()
    log('== SIMULACIÓN (rollback); APPLY=1 para aplicar')
