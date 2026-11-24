"""B8 · Inmovilizado Sage -> Odoo 19 (account_asset_management + l10n_es_account_asset).

Se ejecuta con `odoo shell -d BD < assets.py` (ver run_assets.sh). Sin APPLY=1 simula (rollback).
Idempotente: nunca borra; 2.ª ejecución = 0 cambios. NO genera asientos contables: la amortización
acumulada entra como línea inicial (init_entry=True, sin move) porque su saldo ya viene en la apertura (B7).
Formato de entrada: ~/Documentos/rms/sage/b8/formato_entrada.md

Variables de entorno:
  ASSETS_CSV        inventario (obligatoria)
  ASSETS_COMPANIES  'id:clave,...' p.ej. '1:rms,2:et,3:rjb' (xmlid sage_mig.<clave>_assetprof_<cuenta>,
                    sage_mig.<clave>_asset_<código>)
  ASSETS_CUTOFF     fecha de corte de la amortización acumulada (defecto 2026-12-31)
  ASSETS_SALDOS     CSV opcional cia,cuenta,saldo (21x y 281x de la apertura) para el control contra B7
  ASSETS_REPORT     CSV de detalle (defecto /tmp/sage_assets_report.csv)
  ASSETS_USE_ARCHIVED 1 -> admite cuentas archivadas ('NO USAR'); defecto 0 (la ficha se descarta y se informa)
  APPLY             1 -> commit
"""
import csv
import collections
import os
from datetime import date

APPLY = os.environ.get('APPLY') == '1'
CSV_PATH = os.environ['ASSETS_CSV']
REPORT = os.environ.get('ASSETS_REPORT', '/tmp/sage_assets_report.csv')
SALDOS = os.environ.get('ASSETS_SALDOS', '')
CUTOFF = date.fromisoformat(os.environ.get('ASSETS_CUTOFF', '2026-12-31'))
COMPANIES = {k: int(v) for v, k in (x.split(':') for x in os.environ['ASSETS_COMPANIES'].split(',') if x)}
MOD = 'sage_mig'
CENT = 0.005

report = []          # (cia, acción, objeto, código, detalle)
stats = collections.Counter()
discarded = []       # (cia, código, motivo)
atipicas = []        # (cia, código, activo, amortización, gasto) con cuentas fuera de 20x-22x/28x/68x, cargadas como en Sage


def log(cia, action, obj, code, detail=''):
    report.append((cia, action, obj, code, detail))
    stats[(obj, action)] += 1


def xid(model, cia, kind, code):
    name = '%s_%s_%s' % (cia, kind, code)
    rec = env.ref('%s.%s' % (MOD, name), raise_if_not_found=False)
    return name, (rec if rec and rec._name == model else None)


def set_xid(model, name, rec):
    env['ir.model.data'].create({'module': MOD, 'name': name, 'model': model,
                                 'res_id': rec.id, 'noupdate': True})


def num(s):
    s = (s or '').strip()
    return float(s.replace(',', '.')) if s else 0.0


USE_ARCHIVED = os.environ.get('ASSETS_USE_ARCHIVED') == '1'


def account(cid, code):
    """Cuenta activa; una cuenta archivada (p. ej. 'NO USAR' en Sage, B3) no se usa salvo ASSETS_USE_ARCHIVED=1."""
    a = env['account.account'].with_company(cid).with_context(active_test=False).search([('code', '=', code)], limit=1)
    if a and not a.active:
        if not USE_ARCHIVED:
            return env['account.account'].browse()
        log(str(cid), 'WARN', 'account', code, 'cuenta archivada (NO USAR) usada por el inventario')
    return a


# ---------------------------------------------------------------- lectura y validación
rows, seen = [], set()
raw = {}   # (cia, código) -> (cuenta 21x, cuenta 28x, coste, acumulada) para cuadrar también lo descartado
for i, r in enumerate(csv.DictReader(open(CSV_PATH, encoding='utf-8')), start=2):
    r = {k.strip(): (v or '').strip() for k, v in r.items() if k}
    cia, code = r.get('cia', '').lower(), r.get('codigo', '')
    try:
        if cia not in COMPANIES:
            raise ValueError('sociedad desconocida')
        if not code or (cia, code) in seen:
            raise ValueError('código vacío o duplicado')
        seen.add((cia, code))
        cid = COMPANIES[cia]
        raw[(cia, code)] = (r.get('cuenta_activo', ''), r.get('cuenta_amortizacion', ''), round(num(r.get('valor_adquisicion')), 2), round(num(r.get('amortizacion_acumulada')), 2))
        noamort = r.get('amortizable', 'S').upper() == 'N'   # terreno: ficha sin amortización (perfil linear-limit, residual = coste)
        d = dict(noamort=noamort, cia=cia, cid=cid, code=code, name=r['descripcion'] or code, row=i,
                 acc=r['cuenta_activo'], acc_dep=r['cuenta_amortizacion'], acc_exp=r['cuenta_gasto'],
                 start=date.fromisoformat(r['fecha_adquisicion']),
                 value=round(num(r['valor_adquisicion']), 2),
                 depr=round(num(r['amortizacion_acumulada']), 2),
                 salvage=round(num(r.get('valor_residual')), 2),
                 years=int(num(r.get('vida_util_anios'))), pct=num(r.get('porcentaje_anual')),
                 cuadro=[(date.fromisoformat(x.split(':')[0]), float(x.split(':')[1])) for x in r.get('cuadro', '').split(';') if x],
                 fin=date.fromisoformat(r['fecha_fin']) if r.get('fecha_fin') else None,
                 period='month' if r.get('periodicidad', '').lower().startswith('mes') else 'year')
        if noamort:
            d['salvage'] = d['value']
            if d['depr']:
                raise ValueError('terreno con amortización acumulada')
        if r.get('metodo', 'lineal').lower() not in ('', 'lineal', 'sin_amortizacion'):
            raise ValueError('método no soportado: %s' % r['metodo'])
        if d['value'] <= 0 or d['depr'] < 0 or d['salvage'] < 0:
            raise ValueError('importes no válidos')
        if d['depr'] > d['value'] - d['salvage'] + CENT:
            raise ValueError('amortización acumulada mayor que valor - residual')
        if d['start'] > CUTOFF:
            raise ValueError('fecha de adquisición posterior al corte')
        if not noamort and not (d['years'] > 0 or 0 < d['pct'] <= 100):
            raise ValueError('falta vida útil o porcentaje anual')
        for k, label in (('acc', 'cuenta_activo'), ('acc_dep', 'cuenta_amortizacion'), ('acc_exp', 'cuenta_gasto')):
            a = account(cid, d[k])
            if not a:
                raise ValueError('%s %s no existe en la sociedad o está archivada (NO USAR)' % (label, d[k]))
            d[k + '_rec'] = a
        if not noamort and (not d['acc'].startswith(('20', '21', '22')) or not d['acc_dep'].startswith('28') or not d['acc_exp'].startswith('68')):
            # Decisión de Dani: las cuentas se cargan tal como vienen en Sage (no se corrigen). Se avisa y se lista.
            if os.environ.get('ASSETS_STRICT_ACCOUNTS') == '1':
                raise ValueError('cuentas fuera de 20x-22x/28x/68x')
            log(cia, 'WARN', 'asset', code, 'cuentas atípicas cargadas como en Sage: activo %s, amortización %s, gasto %s' % (
                d['acc'], d['acc_dep'], d['acc_exp']))
            atipicas.append((cia, code, d['acc'], d['acc_dep'], d['acc_exp']))
        rows.append(d)
    except (ValueError, KeyError) as e:
        discarded.append((cia, code, 'fila %d: %s' % (i, e)))
        log(cia, 'DISCARD', 'asset', code, str(e))

# perfil por (cia, cuenta 21x): las cuentas 281/681 deben ser únicas
profiles = collections.OrderedDict()
good = []
for d in rows:
    # Sage lleva una subcuenta 28x por elemento: un perfil por terna de cuentas conserva cada saldo
    key = (d['cia'], d['acc'], d['acc_dep'], d['acc_exp']) if not d['noamort'] else (d['cia'], d['acc'], 'terrenos', d['acc_exp'])
    p = profiles.setdefault(key, dict(dep=d['acc_dep'], exp=d['acc_exp'], rows=[]))
    d['pkey'] = key
    p['rows'].append(d)
    good.append(d)

# ---------------------------------------------------------------- perfiles
Profile = env['account.asset.profile']
prof_rec = {}
for (cia, acc, _dep, _exp), p in profiles.items():
    if not p['rows']:
        continue
    cid = COMPANIES[cia]
    first = p['rows'][0]
    journal = env['account.journal'].search([('company_id', '=', cid), ('type', '=', 'general')], order='id')
    journal = journal.filtered(lambda j: j.code in ('Vario', 'MISC'))[:1] or journal[:1]
    use_pct = sum(1 for d in p['rows'] if d['pct']) >= len(p['rows']) / 2.0
    if first['noamort']:
        # Terrenos: perfil que NO genera cuadro (linear-limit con residual = 100 % del coste => cuota 0). Las cuentas 281/681 son
        # obligatorias en el perfil de OCA; se usan las de la ficha de Sage y nunca reciben apuntes.
        vals = {'name': 'Terrenos (no amortizables)', 'company_id': cid, 'account_asset_id': first['acc_rec'].id,
                'account_depreciation_id': first['acc_dep_rec'].id, 'account_expense_depreciation_id': first['acc_exp_rec'].id,
                'journal_id': journal.id, 'method': 'linear-limit', 'method_time': 'year', 'method_number': 1,
                'method_period': 'year', 'prorata': False, 'salvage_type': 'percent', 'salvage_value': 100.0}
    else:
      vals = {
        'name': 'Sage %s/%s %s' % (acc, _dep[-4:], first['acc_rec'].name[:40]),
        'company_id': cid,
        'account_asset_id': first['acc_rec'].id,
        'account_depreciation_id': first['acc_dep_rec'].id,
        'account_expense_depreciation_id': first['acc_exp_rec'].id,
        'journal_id': journal.id,
        'method': 'linear',
        'method_time': 'percentage' if use_pct else 'year',
        'method_period': 'month' if sum(1 for d in p['rows'] if d['period'] == 'month') > len(p['rows']) / 2.0 else 'year',
        'prorata': use_pct,  # el módulo fuerza prorata si el método no es 'year'
      }
    name, rec = xid('account.asset.profile', cia, 'assetprof', '%s_%s_%s' % (acc, _dep, _exp))
    if rec:
        diff = {k: v for k, v in vals.items() if (rec[k].id if hasattr(rec[k], 'id') else rec[k]) != v}
        diff.pop('company_id', None)
        if diff:
            rec.with_company(cid).write(diff)
            log(cia, 'UPDATE', 'profile', '%s/%s' % (acc, _dep), ','.join(sorted(diff)))
        else:
            log(cia, 'UNCHANGED', 'profile', '%s/%s' % (acc, _dep))
    else:
        rec = Profile.with_company(cid).create(vals)
        set_xid('account.asset.profile', name, rec)
        log(cia, 'CREATE', 'profile', '%s/%s' % (acc, _dep), 'perfil %s' % rec.name)
    prof_rec[(cia, acc, _dep, _exp)] = rec

# ---------------------------------------------------------------- fichas
Asset = env['account.asset']
Line = env['account.asset.line']


def desired(d):
    pr = prof_rec[d['pkey']]
    v = {'name': d['name'], 'code': d['code'], 'profile_id': pr.id, 'date_start': d['start'],
         'purchase_value': d['value'], 'salvage_value': d['salvage'], 'company_id': d['cid'],
         'method': 'linear', 'method_period': d['period'], 'prorata': bool(d['pct'])}
    if d['noamort']:   # terreno: sin cuadro (linear-limit, residual = coste)
        v.update(method='linear-limit', method_period='year', prorata=False, method_time='year', method_number=1)
    elif d['pct']:
        v.update(method_time='percentage', annual_percentage=d['pct'])
    else:
        v.update(method_time='year', method_number=d['years'])
    if d['period'] == 'month':
        v['prorata'] = True  # el módulo exige prorata con periodicidad distinta de anual
    return v


def init_amount(a):
    return round(sum(a.depreciation_line_ids.filtered(
        lambda l: l.type == 'depreciate' and l.init_entry).mapped('amount')), 2)


def differs(a, v):
    for k, val in v.items():
        cur = a[k]
        cur = cur.id if hasattr(cur, 'id') else cur
        if isinstance(val, float):
            if abs((cur or 0.0) - val) > 1e-6:
                return k
        elif cur != val:
            return k
    return None


def board_lines(d):
    """[(fecha, importe)] del cuadro de Sage. Periodicidad mensual: el importe del ejercicio en cuotas a fin de mes."""
    import calendar
    out = []
    for ld, amt in d['cuadro']:
        if d['period'] != 'month':
            out.append((ld, round(amt, 2)))
            continue
        n = d['fin'].month if (d['fin'] and d['fin'].year == ld.year) else 12
        part = round(amt / n, 2)
        for m in range(1, n + 1):
            out.append((date(ld.year, m, calendar.monthrange(ld.year, m)[1]),
                        part if m < n else round(amt - part * (n - 1), 2)))
    return out


def board_sig(a):
    ls = a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate' and not l.init_entry)
    return sorted((l.line_date, round(l.amount, 2)) for l in ls)


def build(a, d):
    """Línea inicial con la amortización previa (sin asiento) + cuadro futuro desde el corte."""
    create_line = a.depreciation_line_ids.filtered(lambda l: l.type == 'create')[:1]
    if d['noamort']:
        # terreno: ficha abierta con la línea de alta y 0 líneas de amortización (ni inicial ni cuadro)
        a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate').with_context(allow_asset_line_update=True).unlink()
        a.with_company(a.company_id.id).validate()
        return
    Line.with_company(a.company_id.id).create({'asset_id': a.id, 'type': 'depreciate', 'amount': d['depr'], 'name': 'Amortización acumulada Sage',
                 'line_date': CUTOFF, 'init_entry': True, 'previous_id': create_line.id,
                 'line_days': 0})
    a = a.with_company(a.company_id.id)
    if d['cuadro']:
        # cuadro futuro tal como figura en el Excel de Sage (importes por ejercicio; mensual = 12 cuotas)
        prev = Line.search([('asset_id', '=', a.id), ('init_entry', '=', True)], limit=1)
        for ld, amt in board_lines(d):
            prev = Line.with_company(a.company_id.id).create({
                'asset_id': a.id, 'type': 'depreciate', 'amount': amt, 'name': 'Cuota según cuadro Sage',
                'line_date': ld, 'previous_id': prev.id, 'line_days': 0})
    else:
        try:
            with env.cr.savepoint():
                a.compute_depreciation_board()
        except Exception as e:  # noqa: BLE001 - cuadro teórico terminado antes del corte con residual pendiente
            if 'conflicts' not in str(e):
                raise
            log(d['cia'], 'WARN', 'asset', d['code'], 'el cuadro teórico acaba en/antes del corte con valor pendiente: '
                'ficha abierta sin cuotas futuras (revisar vida útil con Jorge)')
    a.validate()


for d in good:
    cia, cid = d['cia'], d['cid']
    v = desired(d)
    name, a = xid('account.asset', cia, 'asset', d['code'])
    try:
        with env.cr.savepoint():
            if not a:
                a = Asset.with_company(cid).create(v)
                set_xid('account.asset', name, a)
                build(a, d)
                log(cia, 'CREATE', 'asset', d['code'], 'cuenta %s' % d['acc'])
                continue
            k = differs(a, v)
            if k is None and abs(init_amount(a) - d['depr']) > CENT:
                k = 'amortizacion_acumulada'
            if k is None and d['cuadro'] and board_sig(a) != sorted(board_lines(d)):
                k = 'cuadro'
            if k is None:
                log(cia, 'UNCHANGED', 'asset', d['code'])
                continue
            if a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate' and l.move_id):
                log(cia, 'CONFLICT', 'asset', d['code'], 'cambia %s pero hay cuotas contabilizadas: no se toca' % k)
                continue
            a = a.with_company(cid)
            a.write(v)
            a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate').with_context(
                allow_asset_line_update=True).unlink()
            a.state = 'draft'
            build(a, d)
            log(cia, 'UPDATE', 'asset', d['code'], 'cambia %s' % k)
    except Exception as e:  # noqa: BLE001 - se informa y se descarta la ficha
        discarded.append((cia, d['code'], 'error al crear: %s' % str(e).splitlines()[0][:150]))
        log(cia, 'DISCARD', 'asset', d['code'], 'error: %s' % str(e).splitlines()[0][:150])
env['account.asset'].flush_model()

# ---------------------------------------------------------------- control §5.1 punto 6
failed = {(c, k) for c, k, _ in discarded}
ctrl_rows = [d for d in good if (d['cia'], d['code']) not in failed]
problems = []
by_acc = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])  # exp_v, exp_a, exp_n, got_v, got_a, got_n
for d in ctrl_rows:
    _, a = xid('account.asset', d['cia'], 'asset', d['code'])
    got_v, got_a = round(a.purchase_value, 2), round(a.value_depreciated, 2)
    got_n = round(got_v - got_a, 2)
    exp_n = round(d['value'] - d['depr'], 2)
    if abs(got_v - d['value']) > CENT or abs(got_a - d['depr']) > CENT or abs(got_n - exp_n) > CENT:
        problems.append('ficha %s/%s: esperado %.2f/%.2f/%.2f, Odoo %.2f/%.2f/%.2f' % (
            d['cia'], d['code'], d['value'], d['depr'], exp_n, got_v, got_a, got_n))
    # sin asiento y sin reamortizar el pasado
    if a.depreciation_line_ids.filtered(lambda l: l.move_id and l.type == 'depreciate'):
        problems.append('ficha %s/%s: tiene asiento de amortización' % (d['cia'], d['code']))
    if a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate' and not l.init_entry and l.line_date <= CUTOFF):
        problems.append('ficha %s/%s: cuota no inicial con fecha <= corte' % (d['cia'], d['code']))
    if d['noamort']:
        n_dep = len(a.depreciation_line_ids.filtered(lambda l: l.type == 'depreciate'))
        if n_dep or a.state != 'open' or abs(a.value_residual - d['value']) > CENT:
            problems.append('terreno %s/%s: %d líneas de amortización, estado %s, residual %.2f' % (d['cia'], d['code'], n_dep, a.state, a.value_residual))
        print('CTRL_TERRENO %s %s coste=%.2f lineas_amortizacion=%d %s' % (d['cia'], d['code'], d['value'], n_dep, 'OK' if not n_dep else 'DIF'))
    for key, ev, ea in ((('A', d['cia'], d['acc']), d['value'], 0.0), (('D', d['cia'], d['acc_dep']), 0.0, d['depr'])):
        t = by_acc[key]
        t[0] += ev; t[1] += ea
        t[3] += got_v if key[0] == 'A' else 0.0
        t[4] += got_a if key[0] == 'D' else 0.0
# sumas por cuenta: Odoo (por perfil) vs entrada
odoo_acc = collections.defaultdict(float)
for d in ctrl_rows:
    _, a = xid('account.asset', d['cia'], 'asset', d['code'])
    odoo_acc[('A', d['cia'], a.profile_id.account_asset_id.with_company(d['cid']).code)] += a.purchase_value
    odoo_acc[('D', d['cia'], a.profile_id.account_depreciation_id.with_company(d['cid']).code)] += a.value_depreciated
for key, t in sorted(by_acc.items()):
    exp = t[0] if key[0] == 'A' else t[1]
    got = round(odoo_acc[key], 2)
    ok = abs(exp - got) <= CENT
    print('CTRL_ACC %s %s %s entrada=%.2f odoo=%.2f %s' % (key[1], key[0] == 'A' and 'coste' or 'amort', key[2], exp, got,
                                                              'OK' if ok else 'DIF'))
    if not ok:
        problems.append('cuenta %s %s: entrada %.2f vs Odoo %.2f' % (key[1], key[2], exp, got))
# valor neto por cuenta 21x
net_exp, net_got = collections.defaultdict(float), collections.defaultdict(float)
for d in ctrl_rows:
    _, a = xid('account.asset', d['cia'], 'asset', d['code'])
    net_exp[(d['cia'], d['acc'])] += d['value'] - d['depr']
    net_got[(d['cia'], d['acc'])] += a.purchase_value - a.value_depreciated
for k in sorted(net_exp):
    if abs(net_exp[k] - net_got[k]) > CENT:
        problems.append('valor neto cuenta %s/%s: %.2f vs %.2f' % (k[0], k[1], net_exp[k], net_got[k]))
# contra saldos de la apertura (B7), si se facilitan: 21x = coste, 281x = acumulada
if SALDOS:
    disc = collections.defaultdict(float)   # importes de fichas descartadas, por cuenta (se informan aparte)
    for c, k, _m in discarded:
        if (c, k) in raw:
            ac, ad, v, dp = raw[(c, k)]
            disc[('A', c, ac)] += v
            disc[('D', c, ad)] += dp
    for r in csv.DictReader(open(SALDOS, encoding='utf-8')):
        key = ('A' if r['cuenta'].startswith(('20', '21', '22')) else 'D', r['cia'].lower(), r['cuenta'])
        got = round(odoo_acc.get(key, 0.0), 2)
        dsc = round(disc.get(key, 0.0), 2)
        ok = abs(got + dsc - num(r['saldo'])) <= CENT
        print('CTRL_SALDO %s %s saldo=%s odoo=%.2f descartado=%.2f %s' % (key[1], key[2], r['saldo'], got, dsc, 'OK' if ok else 'DIF'))
        if not ok:
            problems.append('saldo apertura %s/%s: %s vs Odoo %.2f + descartado %.2f' % (key[1], key[2], r['saldo'], got, dsc))
mig_ids = env['ir.model.data'].search([('module', '=', MOD), ('model', '=', 'account.asset')]).mapped('res_id')
moves = Line.search_count([('asset_id', 'in', mig_ids), ('move_id', '!=', False), ('type', '=', 'depreciate')])
if moves:
    problems.append('hay %d cuotas con asiento' % moves)

# ---------------------------------------------------------------- informe
with open(REPORT, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(['cia', 'accion', 'objeto', 'codigo', 'detalle'])
    w.writerows(report)
changes = sum(n for (o, a), n in stats.items() if a in ('CREATE', 'UPDATE'))
migrated = len(ctrl_rows)
print('RESULT filas=%d migradas=%d descartadas=%d cambios=%d %s' % (
    migrated + len(discarded), migrated, len(discarded), changes,
    dict(('%s_%s' % k, v) for k, v in stats.items())))
for c, k, m in discarded:
    print('DISCARDED %s/%s %s' % (c, k, m))
for t in atipicas:
    print('ATIPICA %s/%s activo=%s amort=%s gasto=%s' % t)
print('CONTROL %s' % ('OK' if not problems else 'FAIL'))
for p in problems:
    print('PROBLEM %s' % p)
if APPLY:
    env.cr.commit()
    print('COMMITTED')
else:
    env.cr.rollback()
    print('ROLLBACK (simulación)')
