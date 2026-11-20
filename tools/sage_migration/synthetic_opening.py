#!/usr/bin/env python3
"""B7 · Genera datos SINTÉTICOS de balance y cartera (terceros reales de la BD, importes inventados que cuadran).

Uso: synthetic_opening.py BD CARPETA_SALIDA   (la salida debe quedar bajo ~/Documentos/rms/sage, fuera de git)
Escribe: provisional/{balance,cartera}.csv (pre-cierre, con grupos 6/7), cierre_igual/ (post-cierre sin cambios reales),
cierre_cambios/ (post-cierre con 4 cambios de saldo) y NOTAS_CAMBIOS.txt.
"""
import csv
import os
import random
import subprocess
import sys
from decimal import Decimal

DB, OUT = sys.argv[1], sys.argv[2]
random.seed(20261120)


def psql(sql):
    r = subprocess.run(['docker', 'exec', 'odoo_19-db-1', 'psql', '-U', 'odoo', '-d', DB, '-At', '-F', '\t', '-c', sql],
                       check=True, capture_output=True, text=True)
    return [l.split('\t') for l in r.stdout.splitlines() if l]


def codes(cid, prefix_re):
    return [r[0] for r in psql("select code_store->>'%d' from account_account where code_store->>'%d' ~ '%s' order by 1"
                               % (cid, cid, prefix_re))]


def money(a, b):
    return Decimal(random.randint(int(a * 100), int(b * 100))) / 100


COMP = {1: 'rms', 2: 'et', 3: 'rjb'}
partners = psql("""select min(id), vat, min(name) from res_partner where active and vat ~ '^[A-Z0-9]{9}$'
  and vat !~ '^[A-Z]{2}' group by vat having count(*)=1 order by min(id)""")
random.shuffle(partners)
bal, cart = [], []   # filas comunes a todas las variantes se rellenan por variante
variants = {}


def build(cid, variant):
    """Devuelve (balance_rows, cartera_rows) de una compañía y variante."""
    random.seed(cid * 1000)
    pool = partners[(cid - 1) * 60:(cid - 1) * 60 + 60]
    k = COMP[cid]
    cr = []   # cartera (dict)
    inv = 0

    def fra(p, tipo, imp, divisa='EUR', desc='n', fx=Decimal('0.92')):
        nonlocal inv
        inv += 1
        mm = random.randint(1, 12)
        fecha = '2026-%02d-%02d' % (mm, random.randint(1, 28))
        ven = '2027-%02d-%02d' % (random.randint(1, 6), random.randint(1, 28)) if tipo != 'impagado' else '2026-11-15'
        eur = imp if divisa == 'EUR' else (imp * fx).quantize(Decimal('0.01'))
        cr.append({'compania': k, 'nif': p[1], 'tercero': p[2][:40], 'factura': '%s-%04d' % ('F' if tipo in ('cobro', 'impagado', 'ant_cli') else 'R', inv),
                   'fecha': fecha, 'vencimiento': ven, 'importe': imp, 'divisa': divisa,
                   'importe_eur': eur, 'tipo': tipo, 'descontado': desc})

    for p in pool[:25]:
        for _ in range(random.randint(1, 3)):
            fra(p, 'cobro', money(300, 9000), desc='s' if random.random() < 0.15 else 'n')
    fra(pool[3], 'cobro', -money(100, 500))       # abono pendiente
    fra(pool[5], 'impagado', money(200, 1500))
    fra(pool[6], 'ant_cli', money(500, 2000))
    for p in pool[25:45]:
        for _ in range(random.randint(1, 3)):
            fra(p, 'pago', money(200, 7000))
    for p in pool[45:48]:
        fra(p, 'pago', money(1000, 5000), divisa='USD', fx=Decimal('0.9231'))
    for p in pool[48:51]:
        fra(p, 'acreedor', money(100, 900))
    fra(pool[51], 'ant_prov', money(300, 1200))
    notes = []
    if variant == 'cambios':
        # 1) importe de una factura de cobro cambia  2) una factura de pago desaparece  3) una nueva  4) banco cambia
        i = next(i for i, c in enumerate(cr) if c['tipo'] == 'cobro' and c['descontado'] == 'n' and c['importe'] > 0)
        cr[i]['importe'] += Decimal('250.00'); cr[i]['importe_eur'] += Decimal('250.00')
        notes.append('cobro %s: +250,00' % cr[i]['factura'])
        j = next(i for i, c in enumerate(cr) if c['tipo'] == 'pago' and c['divisa'] == 'EUR')
        notes.append('pago %s (%s EUR) eliminada de la cartera' % (cr[j]['factura'], cr[j]['importe']))
        cr.pop(j)
        fra(pool[52], 'pago', Decimal('3000.00')); cr[-1]['factura'] = 'R-NUEVA'
        notes.append('nueva factura de pago R-NUEVA 3000,00')
    # balance
    rows = []   # (cuenta, debe, haber, divisa, importe_divisa)
    sub = {'cobro': '430000', 'impagado': '431500', 'ant_cli': '438000', 'pago': '400000', 'acreedor': '410000',
           'ant_prov': '407000'}
    grp = {}
    for c in cr:
        g = 'cob_desc' if c['descontado'] == 's' else c['tipo']
        grp[g] = grp.get(g, Decimal(0)) + (c['importe_eur'] if g in ('cobro', 'cob_desc', 'impagado', 'ant_prov') else c['importe_eur'])
    # signo: deudor + para cobro/cob_desc/impagado/ant_prov (importes ya con su signo natural positivo = saldo natural)
    deb_nat = ('cobro', 'cob_desc', 'impagado', 'ant_prov')
    prefix = {'cobro': '430', 'cob_desc': '4311', 'impagado': '4315', 'ant_cli': '438', 'pago': '400', 'acreedor': '410',
              'ant_prov': '407'}
    for g, tot in grp.items():
        for n, part in enumerate([tot * Decimal('0.6'), tot * Decimal('0.4')], start=1):
            part = part.quantize(Decimal('0.01')) if n == 1 else tot - (tot * Decimal('0.6')).quantize(Decimal('0.01'))
            code = (prefix[g] + '000000000')[:3 + 0] if False else prefix[g] + ('%0*d' % (9 - len(prefix[g]), n))
            rows.append((code, part if g in deb_nat else Decimal(0), Decimal(0) if g in deb_nat else part, '', ''))
    desc_tot = grp.get('cob_desc', Decimal(0))
    if desc_tot:
        rows.append(('520800001', Decimal(0), desc_tot, '', ''))
    # resto del balance
    ba = codes(cid, '^572')
    banks = [c for c in ba if c != '572000000'][:4]
    bank1 = Decimal('42000.55') + (Decimal('1500.00') if variant == 'cambios' else 0)
    rows += [(banks[0], bank1, 0, '', ''), (banks[1], Decimal('8100.20'), 0, '', ''),
             (banks[2], Decimal('13846.50'), 0, 'USD', Decimal('15000.00'))]
    ivas = codes(cid, '^4720000(1|2)') [:2]
    ivs = codes(cid, '^4770000(0|2)')[:2]
    rows += [(ivas[0], Decimal('4100.10'), 0, '', ''), (ivas[1], Decimal('1250.00'), 0, '', ''),
             (ivs[0], 0, Decimal('7300.45'), '', ''), (ivs[1], 0, Decimal('2100.00'), '', ''),
             ('472000000', Decimal('333.33'), 0, '', ''), ('475100000', 0, Decimal('1800.00'), '', ''),
             ('475000000', 0, Decimal('950.00'), '', '')]
    rows += [('100000000', 0, Decimal('60000.00'), '', ''), ('112000000', 0, Decimal('12000.00'), '', ''),
             ('213000000', Decimal('85000.00'), 0, '', ''), ('217000000', Decimal('12500.00'), 0, '', ''),
             ('300000000', Decimal('30000.00'), 0, '', ''), ('170000010', 0, Decimal('40000.00'), '', '')]
    if variant == 'provisional':
        rows += [('600000000', Decimal('180000.00'), 0, '', ''), ('700000000', 0, Decimal('215000.00'), '', '')]
        result = Decimal('35000.00')
    else:
        rows += [('129000000', 0, Decimal('35000.00'), '', '')]
        result = Decimal(0)
    net = sum(Decimal(d or 0) - Decimal(h or 0) for _c, d, h, _v, _i in rows)
    plug = -net   # a reservas voluntarias (113): el cuadre de la fabricación, incluye el efecto de los cambios
    rows.append(('113000000', plug if plug > 0 else 0, -plug if plug < 0 else 0, '', ''))
    brows = [{'compania': k, 'cuenta': c, 'debe': d or Decimal(0), 'haber': h or Decimal(0), 'divisa': v, 'importe_divisa': i}
             for c, d, h, v, i in rows]
    return brows, cr, notes


def write(path, rows, cols):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=';', extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({k: (str(v).replace('.', ',') if isinstance(v, Decimal) else v) for k, v in r.items()})


allnotes = []
for variant, folder in (('provisional', 'provisional'), ('igual', 'cierre_igual'), ('cambios', 'cierre_cambios')):
    B, C = [], []
    for cid in COMP:
        b, c, n = build(cid, variant if variant != 'igual' else 'cierre')
        B += b; C += c
        if n:
            allnotes += ['[%s] %s' % (COMP[cid], x) for x in n]
    d = os.path.join(OUT, folder)
    os.makedirs(d, exist_ok=True)
    write(os.path.join(d, 'balance.csv'), B, ['compania', 'cuenta', 'debe', 'haber', 'divisa', 'importe_divisa'])
    write(os.path.join(d, 'cartera.csv'), C, ['compania', 'nif', 'tercero', 'factura', 'fecha', 'vencimiento', 'importe',
                                              'divisa', 'importe_eur', 'tipo', 'descontado'])
    print(folder, len(B), 'filas balance', len(C), 'filas cartera')
open(os.path.join(OUT, 'NOTAS_CAMBIOS.txt'), 'w').write('\n'.join(allnotes) + '\n')
