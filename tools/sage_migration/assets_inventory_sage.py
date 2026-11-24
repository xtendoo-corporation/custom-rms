#!/usr/bin/env python3
"""B-activos · Convierte los 'Partidas de inventario <soc>.csv' de Sage (inmovilizado) al CSV de assets.py.

Uso: python3 -I assets_inventory_sage.py DIR_ENTRADA DIR_SALIDA [CORTE=2026-12-31]
Entrada: 'Partidas de inventario RMS|ET|RJB|EUROPE CHECK.csv' (cp1252, ';'). Cada ficha trae su cabecera
duplicada y una fila por ejercicio con cuota / acumulada / VNC (el ejercicio del corte es el cuadro teórico de Sage).
Salida (DIR_SALIDA):
  inventario.csv        formato de assets.py (+ columnas periodicidad, ultimo_periodo, fecha_fin)
  saldos.csv            cia,cuenta,saldo  (21x coste y 281x acumulada) para el control
  excluidas.csv         fichas que no se migran como ficha de activo y por qué (baja, terreno, sociedad sin compañía...)
  resumen.csv           por sociedad y cuenta: nº, coste, acumulada ejercicio anterior y al corte
Sin dependencias externas. No imprime NIF ni datos de proveedores.
"""
import csv, io, sys, os, collections
from datetime import date

SRC, OUT = sys.argv[1], sys.argv[2]
CUT = date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else date(2026, 12, 31)
FILES = {'rms': 'RMS', 'et': 'ET', 'rjb': 'RJB', 'europe_check': 'EUROPE CHECK'}
NOCIA = set()                     # EUROPE CHECK ya tiene compañía (sociedad solo contable, rama a2)


def num(s):
    s = (s or '').strip().replace('.', '').replace(',', '.')
    return round(float(s), 2) if s else 0.0


def dt(s, short=False):
    s = (s or '').strip()
    if not s:
        return None
    d, m, y = s.split('/')
    y = int(y)
    if y < 100:
        y += 2000
    return date(y, int(m), int(d))


# Correcciones PROPUESTAS a cuentas que el propio Sage tiene mal en la ficha. Desactivadas por defecto (ver abajo).
CORRECCIONES = {
    ('rms', '206000002-0000000144'): {'cuenta_amortizacion': ('280600000', 'la ficha usa como amortización acumulada la propia 206000002; las otras fichas de la 206000002 usan 280600000'),
                                      'cuenta_gasto': ('680000000', 'la ficha usa 681000000 (inmov. material); las otras 206 usan 680000000')},
    ('rms', '219000000-0000000148'): {'cuenta_gasto': ('681000000', 'la ficha usa 691000001 (pérdidas por deterioro, no amortización); el resto de fichas 21x usa 681000000')},
}
# Decisión de Dani: NO se tocan cuentas; se carga tal como viene en Sage. Solo con APLICAR_CORRECCIONES=1 se aplican las propuestas.
SIN_CORRECCIONES = os.environ.get('APLICAR_CORRECCIONES') != '1'
corrected = []
atipicas = []
inv, excl, summ = [], [], collections.defaultdict(lambda: collections.Counter())
saldos = collections.defaultdict(float)
for cia, fn in FILES.items():
    path = os.path.join(SRC, 'Partidas de inventario %s.csv' % fn)
    rows = list(csv.reader(io.StringIO(open(path, encoding='cp1252', newline='').read()), delimiter=';'))
    h = rows[0]
    ix = {c: i for i, c in enumerate(h)}
    sched = collections.defaultdict(list)
    heads = collections.OrderedDict()
    for r in rows[1:]:
        r = r + [''] * (len(h) - len(r))
        k = (r[ix['Cuenta']].strip(), r[ix['Referencia']].strip())
        if r[ix['Nombre']].strip():
            heads.setdefault(k, r)           # la cabecera viene duplicada
        sched[k].append((dt(r[ix['Fecha']]), num(r[ix['Cuota amortizada']]),
                         num(r[ix['Amortización Acumulada']]), num(r[ix['Valor neto contable']])))
    for k, r in heads.items():
        g = lambda c: r[ix[c]].strip()
        code = '%s-%s' % k
        cost = num(g('Importe'))
        to_dep = num(g('Importe a amortizar')) or cost
        salvage = round(cost - to_dep, 2)
        pct = num(g('Porcentaje de amortización contable')) if g('Porcentaje de amortización contable') else num(g('Porcont'))
        years = num(g('Vidautil'))
        start = dt(g('Fecha de inicio de amortización')) or dt(g('Fecha de alta de la partida de inventario'))
        end = dt(g('Fecha fin de amortización')) or dt(g('Finamor'))
        baja = dt(g('Fecha de baja de la partida de inventario'))
        monthly = g('Amortización mensual').lower().startswith('s')
        rows_s = sorted({s[0]: s for s in sched[k] if s[0]}.values(), key=lambda s: s[0])   # la cabecera duplica la 1.ª fila
        desplazada = ''
        if start and start.year == CUT.year and rows_s and rows_s[0][0].year == CUT.year + 1:
            # Sage rotula con el ejercicio siguiente la cuota del año de alta (ejercicio aún abierto): se retrasa un año
            rows_s = [(date(x[0].year - 1, x[0].month, x[0].day),) + x[1:] for x in rows_s]
            desplazada = 'si'
        prev_year = max([s for s in rows_s if s[0] < date(CUT.year, 1, 1)], key=lambda s: s[0], default=None)
        at_cut = [s for s in rows_s if s[0] <= CUT]
        last = at_cut[-1] if at_cut else None
        acc_cut = last[2] if last else 0.0
        estimada = ''
        if not last and start and start <= CUT and cost and (years or pct):
            # Sage aún no ha generado el cuadro del ejercicio: estimación lineal por días (a confirmar con Jorge)
            ann = (to_dep) * ((pct / 100.0) if pct else (1.0 / years))
            acc_cut = round(ann * ((CUT - start).days + 1) / 365.0, 2)
            estimada = 'si'
        acc_prev = prev_year[2] if prev_year else 0.0
        fut = [x for x in rows_s if x[0] > CUT and x[1] > 0]
        cuadro = ';'.join('%s:%.2f' % (x[0].isoformat(), x[1]) for x in fut)
        desc = g('Nombre')
        obs = ' '.join(g('Observaciones').split())
        if obs and obs.lower() not in desc.lower():
            desc = '%s - %s' % (desc, obs[:120])
        base = dict(cia=cia, codigo=code, descripcion=desc, cuenta_activo=g('Cuenta'),
                    fecha_adquisicion=(start or dt(g('Fecha de alta de la partida de inventario'))).isoformat(),
                    valor_adquisicion='%.2f' % cost, amortizacion_acumulada='%.2f' % acc_cut,
                    valor_residual='%.2f' % salvage, metodo=g('Método de amortización').lower() or 'lineal',
                    vida_util_anios=('%g' % years) if years else '', porcentaje_anual=('%g' % pct) if pct else '',
                    cuenta_amortizacion=g('Cuenta contable de amortización acumulada'),
                    cuenta_gasto=g('Cuenta contable de dotación de amortización'),
                    periodicidad='mes' if monthly else 'año',
                    ultimo_periodo=last[0].isoformat() if last else '',
                    fecha_fin=end.isoformat() if end else '', acumulada_ejercicio_anterior='%.2f' % acc_prev,
                    acumulada_estimada=estimada or ('cuadro_desplazado' if desplazada else ''), cuadro=cuadro)
        if not SIN_CORRECCIONES:
            for campo, (nuevo, motivo) in CORRECCIONES.get((cia, code), {}).items():
                corrected.append((cia, code, campo, base[campo], nuevo, motivo))
                base[campo] = nuevo
        why = None
        if cia in NOCIA:
            why = 'sociedad sin compañía en Odoo (EUROPE CHECK: decisión D1 pendiente)'
        elif baja and baja <= CUT:
            why = 'dada de baja el %s' % baja
        elif cost <= 0:
            why = 'valor de adquisición 0'
        elif not (years or pct):
            if g('Cuenta').startswith('210'):
                # Terrenos (decisión de Jorge 24-nov): ficha de activo SIN amortización (perfil 'Terrenos (no amortizables)')
                base['amortizable'] = 'N'
                base['metodo'] = 'sin_amortizacion'
            else:
                why = 'no amortizable (sin vida útil ni %%) fuera de la 210x: sin ficha, solo saldo en la 21x'
        base['_why'] = why
        s = summ[(cia, g('Cuenta'))]
        s['n'] += 1; s['coste_cents'] += int(round(cost * 100)); s['acum_cut_cents'] += int(round(acc_cut * 100))
        s['acum_prev_cents'] += int(round(acc_prev * 100))
        base.setdefault('amortizable', 'S')
        if why:
            excl.append(base)
        else:
            inv.append(base)
        if cia not in NOCIA and not (baja and baja <= CUT) and not (why and why.startswith('no amortizable')):
            saldos[(cia, g('Cuenta'), 'A')] += cost
            if base['cuenta_amortizacion'].startswith('28') and base.get('amortizable') != 'N':
                saldos[(cia, base['cuenta_amortizacion'], 'D')] += acc_cut      # una amortización atípica (no 28x) no se mezcla con la 21x
        if base.get('amortizable') != 'N' and base['cuenta_amortizacion'] and not (base['cuenta_amortizacion'].startswith('28') and base['cuenta_gasto'].startswith('68')):
            atipicas.append((cia, code, g('Cuenta'), base['cuenta_amortizacion'], base['cuenta_gasto'], '%.2f' % cost, '%.2f' % acc_cut))

os.makedirs(OUT, exist_ok=True)
cols = ['cia', 'codigo', 'descripcion', 'cuenta_activo', 'fecha_adquisicion', 'valor_adquisicion', 'amortizacion_acumulada',
        'valor_residual', 'metodo', 'vida_util_anios', 'porcentaje_anual', 'cuenta_amortizacion', 'cuenta_gasto',
        'periodicidad', 'ultimo_periodo', 'fecha_fin', 'acumulada_ejercicio_anterior', 'acumulada_estimada', 'cuadro', 'amortizable']
with open(os.path.join(OUT, 'inventario.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, cols, extrasaction='ignore'); w.writeheader(); w.writerows(inv)
with open(os.path.join(OUT, 'excluidas.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, cols + ['_why'], extrasaction='ignore'); w.writeheader(); w.writerows(excl)
with open(os.path.join(OUT, 'saldos.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['cia', 'cuenta', 'saldo'])
    for (cia, acc, t), v in sorted(saldos.items()):
        w.writerow([cia, acc, '%.2f' % v])
with open(os.path.join(OUT, 'resumen.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['cia', 'cuenta_21x', 'fichas', 'coste', 'acum_ejercicio_anterior', 'acum_al_corte'])
    for (cia, acc), s in sorted(summ.items()):
        w.writerow([cia, acc, s['n'], '%.2f' % (s['coste_cents'] / 100), '%.2f' % (s['acum_prev_cents'] / 100),
                    '%.2f' % (s['acum_cut_cents'] / 100)])
with open(os.path.join(OUT, 'correcciones.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['cia', 'codigo', 'campo', 'valor_sage', 'valor_aplicado', 'motivo']); w.writerows(corrected)
with open(os.path.join(OUT, 'atipicas.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['cia', 'codigo', 'cuenta_activo', 'cuenta_amortizacion', 'cuenta_gasto', 'coste', 'acumulada_al_corte']); w.writerows(atipicas)
tot = collections.Counter(c for c in (e['cia'] for e in inv))
print('fichas a migrar', dict(tot), '| excluidas', dict(collections.Counter((e['cia'], e['_why'][:25]) for e in excl)))
