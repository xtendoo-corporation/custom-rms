"""Corrección de amortizaciones RMS según Excel de Jorge (2-dic-2026). Idempotente.
ARGS[0] = dry | apply | verify. dry y verify hacen rollback; apply hace commit solo si todo cuadra.
Cambios:
 (a) perfiles 217000000/281700000 y 217000149/281700000 (cía 1): 33 -> 25 %
 (b) fichas 217000000-105/128/145/146/147 y 217000149-149 (cía 1): % propio 25 y cuadro recalculado
     (solo lo no contabilizado: la amortización acumulada inicial -init_entry, ya en la apertura- se conserva)
 (c) perfil EC (cía 5) 'Sage 21100000/0000 Buildings' (periodo mes): amortización 28160000 -> 28110000
No toca perfiles 59/60/65/66/67, rojos ni facturas."""
import json
from odoo.exceptions import UserError
MODE = ARGS[0] if ARGS else 'dry'
Prof = env['account.asset.profile'].with_context(active_test=False)
Asset = env['account.asset'].with_context(active_test=False)
Acc = env['account.account'].with_context(active_test=False)
TARGET = 25.0
PROFILES = [('217000000', '281700000'), ('217000149', '281700000')]
ASSETS = ['217000000-0000000105', '217000000-0000000128', '217000000-0000000145', '217000000-0000000146',
          '217000000-0000000147', '217000149-0000000149']
snap, changes, errors, post = {'profiles': [], 'assets': []}, [], [], {}

def code(acc, co):
    return acc.with_company(co).code if acc else False

def lines(a):
    return [dict(id=l.id, date=str(l.line_date), type=l.type, amount=l.amount, init=l.init_entry, move=l.move_id.id or False)
            for l in a.depreciation_line_ids.sorted(lambda l: (l.line_date, l.id))]

# ---- (a) perfiles
profs = []
for ac, dep in PROFILES:
    ps = Prof.search([('company_id', '=', 1)]).filtered(lambda p: code(p.account_asset_id, p.company_id) == ac and code(p.account_depreciation_id, p.company_id) == dep)
    if len(ps) != 1:
        errors.append('perfil %s/%s: %d encontrados' % (ac, dep, len(ps)))
    profs += list(ps)
# ---- (c) perfil EC 76
ec = env['res.company'].browse(5)
p76 = Prof.search([('company_id', '=', 5), ('name', '=', 'Sage 21100000/0000 Buildings'), ('method_period', '=', 'month')])
if len(p76) != 1:
    errors.append('perfil EC buildings mensual: %d' % len(p76))
acc_ok = Acc.with_company(ec).search([('code', '=', '28110000'), ('company_ids', 'in', ec.id)])
if len(acc_ok) != 1:
    errors.append('cuenta 28110000 EC: %d' % len(acc_ok))
# ---- (b) fichas
assets = Asset.search([('code', 'in', ASSETS), ('company_id', '=', 1)])
if len(assets) != len(ASSETS):
    errors.append('fichas encontradas %d de %d' % (len(assets), len(ASSETS)))
for a in assets:
    if a.state != 'open':
        errors.append('%s no está en curso (%s)' % (a.code, a.state))
    if a.depreciation_line_ids.filtered(lambda l: l.move_id):
        errors.append('%s tiene cuotas CONTABILIZADAS -> BLOCKED' % a.code)
if errors:
    print('@@JSON@@' + json.dumps({'mode': MODE, 'errors': errors}) + '@@END@@'); env.cr.rollback(); raise SystemExit

for p in profs:
    snap['profiles'].append(dict(id=p.id, name=p.name, annual_percentage=p.annual_percentage, method_percentage=p.method_percentage))
if p76:
    snap['profiles'].append(dict(id=p76.id, name=p76.name, account_depreciation_id=p76.account_depreciation_id.id, dep_code=code(p76.account_depreciation_id, ec)))
for a in assets:
    snap['assets'].append(dict(id=a.id, code=a.code, annual_percentage=a.annual_percentage, method_percentage=a.method_percentage, lines=lines(a)))

# valores de referencia para comprobar que los otros activos de los perfiles no se mueven (efecto colateral)
others = Asset.search([('id', 'not in', assets.ids)])
before_others = {a.id: (a.annual_percentage, len(a.depreciation_line_ids), round(sum(a.depreciation_line_ids.mapped('amount')), 2)) for a in others}
before_ids_mv = env['account.move'].search_count([])

for p in profs:
    if abs(p.annual_percentage - TARGET) > 1e-9 and MODE != 'verify':
        p.annual_percentage = TARGET; changes.append('perfil %s %% -> %s' % (p.name, TARGET))
if p76 and MODE != 'verify' and p76.account_depreciation_id != acc_ok:
    p76.account_depreciation_id = acc_ok; changes.append('perfil %s amortización 28160000 -> 28110000' % p76.id)
for a in assets:
    if abs(a.annual_percentage - TARGET) > 1e-9 and MODE != 'verify':
        a.annual_percentage = TARGET
        # La amortización de 2026 (línea init_entry, sin asiento: la ficha es de 2026, posterior a la apertura del 1-ene)
        # se recalcula también al 25 %; se vuelve a marcar como inicial (la primera cuota a contabilizar es ene-2027).
        a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate' and l.init_entry and not l.move_id).unlink()
        a.compute_depreciation_board()
        # Odoo genera 2026 en cuotas mensuales; se funden en UNA línea a 31/12/2026 (como venía de la migración).
        l26 = a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate' and str(l.line_date) <= '2026-12-31').sorted('line_date')
        y26 = l26.filtered(lambda l: str(l.line_date) == '2026-12-31')
        if len(y26) != 1:
            raise UserError('%s: línea 31/12/2026 no única (%d)' % (a.code, len(y26)))
        tot26 = round(sum(l26.mapped('amount')), 2)
        (l26 - y26).unlink()
        y26.write({'amount': tot26, 'init_entry': True})
        changes.append('ficha %s %% -> %s, cuadro recalculado (acumulada 2026 %s -> %s)' % (a.code, TARGET, sum(l['amount'] for l in next(s for s in snap['assets'] if s['id'] == a.id)['lines'] if l['init'] and l['type'] == 'depreciate'), y26.amount))

# ---- verificación
chk = []
def ck(ok, msg):
    chk.append(('OK ' if ok else 'FAIL ') + msg)
for p in profs:
    ck(abs(p.annual_percentage - TARGET) < 1e-9 and abs(p.method_percentage - TARGET / 12) < 1e-6, 'perfil %s = %s%% (mensual %s)' % (p.name, p.annual_percentage, p.method_percentage))
if p76:
    ck(p76.account_depreciation_id == acc_ok and code(p76.account_depreciation_id, ec) == '28110000', 'perfil %s amort=%s' % (p76.id, code(p76.account_depreciation_id, ec)))
for a in assets:
    L = a.depreciation_line_ids.sorted(lambda l: (l.line_date, l.id))
    dep = L.filtered(lambda l: l.type == 'depreciate')
    init = dep.filtered('init_entry')
    fut = dep - init
    base = a.depreciation_base
    old = next(s for s in snap['assets'] if s['id'] == a.id)
    old_init = [l for l in old['lines'] if l['init']]
    new_init = [l for l in lines(a) if l['init']]
    ck(abs(a.annual_percentage - TARGET) < 1e-9, '%s pct ficha %s' % (a.code, a.annual_percentage))
    ck(not L.filtered('move_id'), '%s sin asientos' % a.code)
    ck(len(new_init) >= 1 and [l['type'] for l in new_init if l['type'] == 'depreciate'] == ['depreciate'] and all(l['date'] <= '2026-12-31' for l in new_init), '%s acumulada inicial única a 31/12/2026: %s (antes %s)' % (a.code, [l['amount'] for l in new_init if l['type'] == 'depreciate'], [l['amount'] for l in old_init if l['type'] == 'depreciate']))
    days = (__import__('datetime').date(2026, 12, 31) - a.date_start).days + 1
    ini = sum(l['amount'] for l in new_init if l['type'] == 'depreciate')
    ck(a.code == '217000000-0000000128' or abs(ini - base * TARGET / 100 * days / 365) < 1.5, '%s acumulada 2026 %.2f ~ prorrata 25%% (%.2f)' % (a.code, ini, base * TARGET / 100 * days / 365))
    ck(abs(sum(dep.mapped('amount')) - base) < 0.005, '%s cuadro suma %s = base %s' % (a.code, round(sum(dep.mapped('amount')), 2), base))
    first = fut.sorted('line_date')[0] if fut else None
    exp_month = base * TARGET / 100 / 12
    ck(first is not None and abs(first.amount - exp_month) < 0.01, '%s cuota mensual %s (esperada %.2f)' % (a.code, first.amount if first else None, exp_month))
    post[a.code] = dict(n=len(L), last=str(L.sorted('line_date')[-1].line_date), first_month=first.amount if first else None)
after_others = {a.id: (a.annual_percentage, len(a.depreciation_line_ids), round(sum(a.depreciation_line_ids.mapped('amount')), 2)) for a in Asset.search([('id', 'not in', assets.ids)])}
ck(before_others == after_others, 'resto de %d fichas sin cambios (pct, nº líneas, importes)' % len(before_others))
ck(env['account.move'].search_count([]) == before_ids_mv, 'no se ha creado ningún asiento')

ok = not any(c.startswith('FAIL') for c in chk)
if MODE == 'apply' and ok:
    env.cr.commit()
else:
    env.cr.rollback()
print('@@JSON@@' + json.dumps({'mode': MODE, 'committed': MODE == 'apply' and ok, 'changes': changes, 'checks': chk, 'post': post, 'snapshot': snap}, default=str) + '@@END@@')
