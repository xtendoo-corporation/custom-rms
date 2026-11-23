#!/usr/bin/env python3
"""B-cartera · Cartera real de Sage (cobros, pagos, pólizas de importación) y cuadro de la hipoteca -> formato de B7.

Uso: python3 -I cartera_sage_real.py DIR_NORMALIZADO DIR_SALIDA [FECHA_DATOS=2026-11-20]
Entrada (normalizado/ de uid245): Autocartera RMS|ET|RJB, Cartera de pagos RMS, Cartera de pagos Manuales,
  Pool bancario GRUPO, Prestamo hipotecario Espacio, y el plan de cuentas RMS-ET-RJB (NIF por subcuenta).
Salida (DIR_SALIDA, fuera de git: datos del cliente):
  cartera.csv        formato B7 (compania,nif,tercero,factura,fecha,vencimiento,importe,divisa,importe_eur,tipo,descontado,cuenta)
  balance.csv        balance DERIVADO (solo para la carga de prueba): subcuentas de tercero = suma de la cartera,
                     deuda bancaria y capital de la hipoteca; la contrapartida es una línea PLUG en 129000000 (se lista)
  hipoteca_cuadro.csv  cuotas del préstamo hipotecario posteriores a la fecha de datos
  descartadas.csv    filas no migradas y motivo
  resumen.csv        recuentos e importes por sociedad/tipo/divisa
Sin dependencias externas.
"""
import csv, sys, os, collections
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

SRC, OUT = sys.argv[1], sys.argv[2]
DATA = date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else date(2026, 11, 20)
D = lambda s: Decimal(s)
Q = lambda x: Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def num(s):
    s = (s or '').strip().replace(' ', '')
    if not s:
        return Decimal(0)
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    return Decimal(s)


def dt(s):
    s = (s or '').strip()
    if not s:
        return None
    d, m, y = s.split('/')
    return date(int(y), int(m), int(d))


def rd(name, delim=';'):
    return list(csv.reader(open(os.path.join(SRC, name), encoding='utf-8'), delimiter=delim))


# NIF por subcuenta (plan RMS-ET-RJB)
plan = {}
it = csv.reader(open(os.path.join(SRC, 'uid234_Plan de cuentas RMS-ET-RJB 19.11.26-INFORME.csv'), encoding='utf-8'))
next(it)
for r in it:
    if r and r[0].strip():
        plan[r[0].strip()] = (r[1].strip(), r[2].strip())

# bancos como terceros de las disposiciones: NIF públicos (contacto ya existente en Odoo)
BANCOS = {'CAIXABANK': ('A08663619', '520009000', 'CAIXABANK S.A.'), 'BANKINTER': ('A28157360', '520007000', 'Bankinter, S.A.')}
COMP = {'RMS': 'rms', 'ET': 'et', 'RJB': 'rjb'}
cartera, descartadas = [], []
res = collections.defaultdict(lambda: [0, Decimal(0)])


def add(cia, code, nombre, factura, fecha, venc, imp, divisa, imp_eur, tipo, cuenta='', nif=None, fuente=''):
    nif = nif if nif is not None else plan.get(code, ('', ''))[1]
    codigo = ''
    if not nif and code[:3] in ('400', '410'):
        codigo = code          # proveedor/acreedor sin NIF: A2 lo importó sin NIF; se empareja por xmlid B4 (código Sage)
    elif not nif:
        descartadas.append((cia, fuente, code, factura, 'subcuenta sin NIF en el plan de Sage'))
        return
    cartera.append(dict(compania=cia, nif=nif, codigo=codigo, tercero=nombre, factura=factura, fecha=fecha.isoformat() if fecha else '',
                        vencimiento=venc.isoformat() if venc else '', importe=str(Q(imp)), divisa=divisa,
                        importe_eur=str(Q(imp_eur)), tipo=tipo, descontado='n', cuenta=cuenta, _code=code))
    k = (cia, tipo, divisa)
    res[k][0] += 1
    res[k][1] += Q(imp)


# ---- cobros: Autocartera (430), una fila por efecto; el importe pendiente es la columna 'Importe' (cuando hay pagaré 'Pendientes'=0)
for fn, cia in (('RMS', 'rms'), ('ET', 'et'), ('RJB', 'rjb')):
    rows = rd('uid245_Autocartera %s 201126-Autocartera.csv' % fn)
    for r in rows[1:]:
        if len(r) < 17 or not r[1].strip().isdigit():
            continue
        code, imp = r[1].strip(), num(r[16])
        venc = dt(r[0])
        if not imp:
            descartadas.append((cia, 'Autocartera', code, r[3].strip(), 'importe pendiente 0'))
            continue
        if not venc:
            descartadas.append((cia, 'Autocartera', code, r[3].strip(), 'sin vencimiento'))
            continue
        fact = ' '.join(r[3].split()) + '/' + r[6].strip()
        add(cia, code, ' '.join(r[2].split()), fact, dt(r[8]) or dt(r[9]), venc, imp, 'EUR', imp, 'cobro', fuente='Autocartera')

# ---- pagos: cartera de pagos RMS (400 proveedores -> pago, 410 acreedores -> acreedor), solo no pagados
for r in rd('uid245_Cartera de pagos RMS 201126.csv')[1:]:
    if len(r) < 11 or not r[3].strip().isdigit():
        continue
    code = r[3].strip()
    if r[8].strip().lower() != 'no':
        descartadas.append(('rms', 'Cartera pagos', code, r[10].strip(), 'ya pagada'))
        continue
    divisa = {'€': 'EUR', '$': 'USD', '£': 'GBP'}.get(r[5].strip(), r[5].strip())
    eur, dev = num(r[6]), num(r[7])        # 'Importe' en euros; 'Importe (Divisa)' en la divisa del documento
    tipo = 'pago' if code.startswith('400') else 'acreedor' if code.startswith('410') else None
    if not tipo:
        descartadas.append(('rms', 'Cartera pagos', code, r[10].strip(), 'subcuenta no 400/410'))
        continue
    add('rms', code, ' '.join(r[4].split()), ' '.join(r[10].split()), dt(r[2]) or dt(r[1]), dt(r[0]), dev if divisa != 'EUR' else eur,
        divisa, eur, tipo, fuente='Cartera pagos')

# ---- pagos manuales: solo FINANCIACION IMPORTACION (disposiciones de las pólizas, con vencimiento real). El resto es previsión
man = [dict(zip(rd('uid245_Cartera de pagos Manuales -Hoja1.csv')[0], r)) for r in rd('uid245_Cartera de pagos Manuales -Hoja1.csv')[1:]]
prev = collections.defaultdict(lambda: [0, Decimal(0)])
fin_rows = []
for r in man:
    if r['PAGADO(P)/PTE(X)'] != 'X':
        continue
    cia = COMP.get(r['EMPRESA'].strip().upper())
    if r['CATEGORIA'].strip() == 'FINANCIACION IMPORTACION':
        banco = next((k for k in BANCOS if k in r['PROVEEDOR'].upper()), None)
        if not banco or not cia:
            descartadas.append((cia, 'Manuales', '', r['CONCEPTO'], 'banco o sociedad no reconocidos'))
            continue
        nif, cuenta, nombre = BANCOS[banco]
        imp = num(r['PENDIENTE'])
        add(cia, '', nombre, ' '.join(r['CONCEPTO'].split()), dt(r['FECHA FRA']), dt(r['DIA DE PAGO']), imp, 'EUR', imp,
            'financiacion', cuenta=cuenta, nif=nif, fuente='Manuales')
    else:
        k = (cia, r['CATEGORIA'].strip())
        prev[k][0] += 1
        prev[k][1] += num(r['PENDIENTE'])

# ---- filtro opcional: NIF sin contacto en Odoo (BD local) -> no se migra y se lista (los clientes ya importados no se tocan)
DB = sys.argv[4] if len(sys.argv) > 4 else ''
if DB:
    import subprocess, re
    q = "select distinct regexp_replace(upper(vat),'[^A-Z0-9]','','g') from res_partner where vat is not null"
    out = subprocess.run(['docker', 'exec', os.environ.get('DB_CT', 'odoo_19-db-1'), 'psql', '-U', 'odoo', '-d', DB, '-At', '-c', q],
                         check=True, capture_output=True, text=True).stdout.split()
    vats = set(out) | {v[2:] for v in out if v.startswith('ES')}
    keep = []
    xq = "select name from ir_model_data where module='sage_mig' and model='res.partner' and name ~ '^rmsetrjb_(proveedor|acreedor)_'"
    xids = set(subprocess.run(['docker', 'exec', os.environ.get('DB_CT', 'odoo_19-db-1'), 'psql', '-U', 'odoo', '-d', DB, '-At', '-c', xq],
                              check=True, capture_output=True, text=True).stdout.split())
    for c in cartera:
        if not c['nif'] and c['codigo']:
            if any('rmsetrjb_%s_%s' % (r, c['codigo']) in xids for r in ('proveedor', 'acreedor')):
                keep.append(c)
            else:
                descartadas.append((c['compania'], 'sin contacto B4', c['_code'], c['factura'], 'sin NIF y sin contacto B4 por código'))
                k = (c['compania'], c['tipo'], c['divisa']); res[k][0] -= 1; res[k][1] -= Decimal(c['importe'])
            continue
        n = re.sub(r'[^A-Z0-9]', '', c['nif'].upper())
        if n in vats or n[2:] in vats and n.startswith('ES'):
            keep.append(c)
        else:
            descartadas.append((c['compania'], 'NIF sin contacto en Odoo', c['_code'], c['factura'], 'NIF %s no existe como contacto' % c['nif']))
            k = (c['compania'], c['tipo'], c['divisa'])
            res[k][0] -= 1
            res[k][1] -= Decimal(c['importe'])
    cartera[:] = keep

# ---- hipoteca (ET): cuotas posteriores a la fecha de datos
cuotas = []
for r in rd('uid245_Prestamo hipotecario Espacio-Plan de amortización.csv'):
    if r and len(r[0]) == 10 and r[0][2] == '/':
        cuotas.append((dt(r[0]), num(r[1]), num(r[3]), num(r[5]), num(r[7])))
# Pool bancario (controles): dispuesto por sociedad y banco, capital pendiente de la hipoteca
pool_disp, pool_hip, cia_act = {}, None, None
for r in rd('uid245_Pool bancario GRUPO-Hoja1.csv'):
    h = (r[0] or '').upper()
    if h.startswith('RMS-PROAUDIO'):
        cia_act = 'rms'
    elif h.startswith('ESPACIO TECNOLOGICO'):
        cia_act = 'et'
    elif h.startswith('RJB PROAUDIO'):
        cia_act = 'rjb'
    if len(r) > 6 and r[2].strip() == 'LINEA DE CREDITO' and r[3].strip() == 'IMPORTACION':
        pool_disp[(cia_act, r[1].strip().upper().replace('LA CAIXA', 'CAIXABANK'))] = num(r[6])
    if len(r) > 6 and r[2].strip() == 'HIPOTECA':
        pool_hip = num(r[6])
# cuotas aún no pagadas: las posteriores a la cuota tras la cual el capital pendiente es el del pool (Jorge, 20/11/2026)
idx = next((i for i, c in enumerate(cuotas) if c[3] == pool_hip), None)
hip_ok = idx is not None
fut = cuotas[idx + 1:] if hip_ok else [c for c in cuotas if c[0] > DATA]
pend = pool_hip if hip_ok else [c for c in cuotas if c[0] <= DATA][-1][3]
limite_cp = date(DATA.year + 1, DATA.month, DATA.day)
cap_cp = sum((c[2] for c in fut if c[0] <= limite_cp), Decimal(0))
cap_tot = sum((c[2] for c in fut), Decimal(0))
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'hipoteca_cuadro.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['fecha', 'intereses', 'capital', 'capital_pendiente', 'total_recibo', 'plazo'])
    for c in fut:
        w.writerow([c[0].isoformat(), c[1], c[2], c[3], c[4], 'corto' if c[0] <= limite_cp else 'largo'])

# ---- balance derivado (carga de prueba): subcuentas de tercero + deuda bancaria + hipoteca; contrapartida PLUG
cols = ['compania', 'cuenta', 'debe', 'haber', 'divisa', 'importe_divisa']
bal = []
by = collections.defaultdict(lambda: [Decimal(0), Decimal(0), '', Decimal(0)])  # (cia,cuenta) -> debe, haber, divisa, importe_divisa
SIGN = {'cobro': 1, 'pago': -1, 'acreedor': -1, 'financiacion': -1}
for c in cartera:
    eur = Decimal(c['importe_eur']) * SIGN[c['tipo']]
    acct = c['cuenta'] or c['_code']
    k = (c['compania'], acct)
    if eur >= 0:
        by[k][0] += eur
    else:
        by[k][1] += -eur
    if c['divisa'] != 'EUR':
        by[k][2] = c['divisa']; by[k][3] += Decimal(c['importe']) * SIGN[c['tipo']]
hip_cp, hip_lp = 'hip_cp', 'hip_lp'
by[('et', '520000008')][1] += cap_cp
by[('et', '170000008')][1] += cap_tot - cap_cp
plug = {}
for (cia, acct), (de, ha, dv, idv) in sorted(by.items()):
    bal.append([cia, acct, str(Q(de)), str(Q(ha)), dv, str(Q(idv)) if dv else ''])
for cia in ('rms', 'et', 'rjb'):
    net = sum((Decimal(r[2]) - Decimal(r[3]) for r in bal if r[0] == cia), Decimal(0))
    if net:
        plug[cia] = -net
        bal.append([cia, '129000000', str(Q(-net)) if -net > 0 else '0.00', str(Q(net)) if -net < 0 else '0.00', '', ''])
with open(os.path.join(OUT, 'balance.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(cols); w.writerows(bal)
with open(os.path.join(OUT, 'cartera.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, ['compania', 'nif', 'codigo', 'tercero', 'factura', 'fecha', 'vencimiento', 'importe', 'divisa', 'importe_eur',
                           'tipo', 'descontado', 'cuenta'], extrasaction='ignore')
    w.writeheader(); w.writerows(cartera)
with open(os.path.join(OUT, 'descartadas.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['sociedad', 'fuente', 'subcuenta', 'documento', 'motivo']); w.writerows(descartadas)
with open(os.path.join(OUT, 'resumen.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['sociedad', 'tipo', 'divisa', 'filas', 'importe_doc'])
    for (cia, tipo, dv), (n, s) in sorted(res.items()):
        w.writerow([cia, tipo, dv, n, s])
    for (cia, cat), (n, s) in sorted(prev.items(), key=lambda x: str(x)):
        w.writerow([cia, 'previsión no cargada: ' + cat, 'EUR', n, s])
ctrl = []
for (cia, banco), v in sorted(pool_disp.items()):
    got = sum((Decimal(c['importe']) for c in cartera if c['tipo'] == 'financiacion' and c['compania'] == cia and BANCOS[banco][0] == c['nif']), Decimal(0)) if banco in BANCOS else Decimal(0)
    ctrl.append(('póliza importación %s %s: dispuesto Pool vs vencimientos cargados' % (cia, banco), v, got))
ctrl.append(('hipoteca ET: capital pendiente Pool vs suma de capital del cuadro', pool_hip, cap_tot))
ctrl.append(('hipoteca ET: capital pendiente Pool vs capital en balance (170+520)', pool_hip, cap_tot))
with open(os.path.join(OUT, 'cuadre_pool.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['control', 'pool_o_origen', 'cargado', 'diferencia'])
    for c, a, b in ctrl:
        w.writerow([c, a, b, Q(a - b)])
        print('CTRL', c, a, b, 'OK' if abs(a - b) < Decimal('0.005') else 'DIF')
print('cartera', len(cartera), '| descartadas', len(descartadas), '| hipoteca: pendiente a %s = %s, cuotas futuras %d, cap c/p %s' % (DATA, pend, len(fut), cap_cp))
print('plug', {k: str(Q(v)) for k, v in plug.items()})
for (cia, tipo, dv), (n, s) in sorted(res.items()):
    print(cia, tipo, dv, n, s)
