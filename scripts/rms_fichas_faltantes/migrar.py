"""Migra a Odoo las fichas de inmovilizado del Excel de Jorge (2-dic-2026) que faltan. Idempotente, SIN asientos.
ARGS[0] = dry | apply | verify (dry y verify -> rollback; apply -> commit solo si todos los controles cuadran).
DATA (prefijo inyectado por go.sh) = lista de fichas de fichas_vivas.json (solo las NO dadas de baja).
Cómo carga como las 114 de RMS (tools/sage_migration/assets.py): ficha 'open' con línea 'create', UNA línea inicial
'Amortización acumulada Sage' a 31/12/2026 (init_entry=True, sin move: su saldo ya viene en la apertura) y cuadro futuro
'Cuota según cuadro Sage' en cuotas mensuales; % propio = col. I del Excel o, si no hay, col. H. No toca perfiles ni fichas existentes.
Cuenta de amortización: el Excel usa 281000007 (archivada 'NO USAR'); DEP_OVERRIDE la sustituye por la 281700000 (perfil 12 existente)."""
import json, calendar
from datetime import date
MODE = ARGS[0] if ARGS else 'dry'
DEP_OVERRIDE = {'281000007': '281700000'}
CUT = date(2026, 12, 31)
CIA = 1
co = env['res.company'].browse(CIA)
Asset = env['account.asset'].with_context(active_test=False)
Line = env['account.asset.line']
Prof = env['account.asset.profile'].with_context(active_test=False)
Acc = env['account.account'].with_context(active_test=False)
Move = env['account.move']
ML = env['account.move.line']
errors, changes, chk = [], [], []
def ck(ok, msg): chk.append(('OK ' if ok else 'FAIL ') + msg)
def code(a): return a.with_company(co).code if a else False

# ---- estado previo (para comprobar que no se mueve nada más)
n_moves = Move.search_count([]); n_ml = ML.search_count([])
accs_all = Acc.with_company(co).search([('company_ids', 'in', CIA), '|', '|', '|', ('code', '=like', '21%'), ('code', '=like', '28%'), ('code', '=like', '68%'), ('code', '=like', '20%')])
def balances():
    return {code(a): round(sum(ML.search([('account_id', '=', a.id), ('company_id', '=', CIA)]).mapped('balance')), 2) for a in accs_all}
bal0 = balances()
others0 = {a.id: (a.annual_percentage, a.state, a.purchase_value, len(a.depreciation_line_ids), round(sum(a.depreciation_line_ids.mapped('amount')), 2)) for a in Asset.search([('company_id', '=', CIA)])}

def prof_for(d):
    dep = DEP_OVERRIDE.get(d['dep'], d['dep'])
    ps = Prof.search([('company_id', '=', CIA)]).filtered(lambda p: code(p.account_asset_id) == d['acc'] and code(p.account_depreciation_id) == dep and code(p.account_expense_depreciation_id) == d['exp'])
    return ps, dep

def board_lines(d):
    fin = date.fromisoformat(d['fin']) if d['fin'] else None
    out = []
    for ld, amt in d['cuadro']:
        ld = date.fromisoformat(ld)
        n = fin.month if (fin and fin.year == ld.year) else 12
        part = round(amt / n, 2)
        for m in range(1, n + 1):
            out.append((date(ld.year, m, calendar.monthrange(ld.year, m)[1]), part if m < n else round(amt - part * (n - 1), 2)))
    return out

todo = []
for d in DATA:
    ps, dep = prof_for(d)
    if len(ps) != 1:
        errors.append('%s: perfil %s/%s/%s: %d encontrados (no se crean perfiles)' % (d['code'], d['acc'], dep, d['exp'], len(ps))); continue
    d['_p'] = ps
    xn = 'rms_asset_%s' % d['code']
    ex = Asset.search([('code', '=', d['code']), ('company_id', '=', CIA)])
    if ex or env.ref('sage_mig.' + xn, raise_if_not_found=False):
        changes.append('YA EXISTE %s (sin cambios)' % d['code']); continue
    if d['baja']:
        errors.append('%s tiene fecha de baja %s: no se migra' % (d['code'], d['baja'])); continue
    todo.append((d, xn))
if errors:
    print('@@JSON@@' + json.dumps({'mode': MODE, 'errors': errors}) + '@@END@@'); env.cr.rollback(); raise SystemExit

created = []
if MODE != 'verify':
    for d, xn in todo:
        p = d['_p']
        v = {'name': d['name'], 'code': d['code'], 'profile_id': p.id, 'date_start': d['start'], 'purchase_value': d['value'],
             'salvage_value': 0.0, 'company_id': CIA, 'method': 'linear', 'method_period': 'month', 'prorata': True,
             'method_time': 'percentage', 'annual_percentage': d['pct']}
        a = Asset.with_company(CIA).create(v)
        env['ir.model.data'].create({'module': 'sage_mig', 'name': xn, 'model': 'account.asset', 'res_id': a.id, 'noupdate': True})
        create_line = a.depreciation_line_ids.filtered(lambda l: l.type == 'create')[:1]
        prev = Line.with_company(CIA).create({'asset_id': a.id, 'type': 'depreciate', 'amount': d['depr'], 'name': 'Amortización acumulada Sage',
                                              'line_date': CUT, 'init_entry': True, 'previous_id': create_line.id, 'line_days': 0})
        a = a.with_company(CIA)
        for ld, amt in board_lines(d):
            prev = Line.with_company(CIA).create({'asset_id': a.id, 'type': 'depreciate', 'amount': amt, 'name': 'Cuota según cuadro Sage',
                                                  'line_date': ld, 'previous_id': prev.id, 'line_days': 0})
        a.validate()
        created.append(a)
        changes.append('CREADA %s (perfil %s, %s %%, coste %s, acumulada %s)' % (d['code'], p.id, d['pct'], d['value'], d['depr']))
    env['account.asset'].flush_model()

# ---- verificación (siempre sobre todas las fichas de DATA, creadas ahora o antes)
for d in DATA:
    a = Asset.search([('code', '=', d['code']), ('company_id', '=', CIA)])
    if len(a) != 1:
        if MODE == 'verify' or created: ck(False, '%s: %d fichas' % (d['code'], len(a)))
        continue
    p = a.profile_id
    L = a.depreciation_line_ids.sorted(lambda l: (l.line_date, l.id))
    dep = L.filtered(lambda l: l.type == 'depreciate')
    ini = dep.filtered('init_entry'); fut = dep - ini
    ck(a.state in ('open', 'close'), '%s estado %s' % (d['code'], a.state))
    ck(code(p.account_asset_id) == d['acc'] and code(p.account_depreciation_id) == DEP_OVERRIDE.get(d['dep'], d['dep']) and code(p.account_expense_depreciation_id) == d['exp'], '%s cuentas perfil %s/%s/%s' % (d['code'], code(p.account_asset_id), code(p.account_depreciation_id), code(p.account_expense_depreciation_id)))
    ck(abs(a.annual_percentage - d['pct']) < 1e-9 and a.method_time == 'percentage', '%s %% propio %s (Excel %s)' % (d['code'], a.annual_percentage, d['pct']))
    ck(abs(a.purchase_value - d['value']) < .005 and str(a.date_start) == d['start'], '%s coste %s y fecha %s' % (d['code'], a.purchase_value, a.date_start))
    ck(len(ini) == 1 and abs(ini.amount - d['depr']) < .005 and str(ini.line_date) == str(CUT), '%s acumulada inicial %s a 31/12/2026' % (d['code'], ini.mapped('amount')))
    ck(abs(sum(dep.mapped('amount')) - d['value']) < .005, '%s cuadro suma %s = coste %s' % (d['code'], round(sum(dep.mapped('amount')), 2), d['value']))
    ck(not L.filtered('move_id') and not a.account_move_line_ids, '%s sin asientos ni apuntes' % d['code'])
    ck(all(l.line_date > CUT for l in fut), '%s cuotas futuras todas > 31/12/2026 (primera %s)' % (d['code'], fut.sorted('line_date')[:1].line_date))
    exp_y = {}
    for ld, amt in d['cuadro']: exp_y[ld[:4]] = exp_y.get(ld[:4], 0) + amt
    got_y = {}
    for l in fut: got_y[str(l.line_date.year)] = round(got_y.get(str(l.line_date.year), 0) + l.amount, 2)
    ck(all(abs(got_y.get(y, 0) - v) < .005 for y, v in exp_y.items()) and set(got_y) == set(exp_y), '%s cuotas anuales = cuadro del Excel %s' % (d['code'], exp_y))
ck(Move.search_count([]) == n_moves and ML.search_count([]) == n_ml, 'ningún asiento ni apunte nuevo (%d asientos, %d apuntes)' % (n_moves, n_ml))
ck(balances() == bal0, 'saldos de %d cuentas 20x/21x/28x/68x sin cambios' % len(bal0))
now = {a.id: (a.annual_percentage, a.state, a.purchase_value, len(a.depreciation_line_ids), round(sum(a.depreciation_line_ids.mapped('amount')), 2)) for a in Asset.search([('company_id', '=', CIA)], )}
ck(all(now.get(k) == v for k, v in others0.items()), 'las %d fichas previas no cambian' % len(others0))
ok = not any(c.startswith('FAIL') for c in chk)
if MODE == 'apply' and ok: env.cr.commit()
else: env.cr.rollback()
print('@@JSON@@' + json.dumps({'mode': MODE, 'committed': MODE == 'apply' and ok, 'changes': changes, 'checks': chk, 'n_assets_before': len(others0), 'new_ids': [a.id for a in created]}, default=str) + '@@END@@')
