"""Extrae de las 'Partidas de inventario <sociedad>.csv' de Sage (RMS) el % anual por perfil de inmovilizado.

Uso (python3 -I, fuera de Odoo; los CSV originales son confidenciales y NO van a git):
    python3 -I extraer_porcentajes.py <carpeta_con_los_csv> > porcentajes_inmovilizado.csv

Fuente: columna H «Porcont» del Excel/CSV de inmovilizado de Jorge (1 fila por partida; el export la duplica).
Clave de perfil = (sociedad, cuenta de inmovilizado 21x, cuenta de amortización acumulada 28x), igual que el
perfil creado en la migración (xmlid sage_mig.<cia>_assetprof_<21x>_<28x>_<68x>).
Si dentro de un mismo perfil hay varios % distintos, se elige el más frecuente (empate: el de mayor importe)
y se listan los demás en la columna `otros_pct`. Las partidas sin Porcont (vacío/0) no aportan %.
"""
import collections
import csv
import os
import sys

FILES = {1: 'RMS', 2: 'ET', 3: 'RJB', 5: 'EUROPE CHECK'}


def num(s):
    s = (s or '').strip().replace('.', '').replace(',', '.')
    return float(s) if s else 0.0


def main(folder):
    out = csv.writer(sys.stdout, lineterminator='\n')
    out.writerow(['company_id', 'cuenta_activo', 'cuenta_amortizacion', 'pct_anual', 'n_partidas', 'otros_pct', 'sin_pct'])
    for cid, name in FILES.items():
        path = os.path.join(folder, 'Partidas de inventario %s.csv' % name)
        rows = list(csv.reader(open(path, encoding='cp1252', newline=''), delimiter=';'))
        head = rows[0]
        i_dep = [i for i, h in enumerate(head) if h.startswith('Cuenta contable de amortiz')][0]
        i_imp = head.index('Importe')
        groups = collections.OrderedDict()
        seen = set()
        for r in rows[1:]:
            if len(r) < 20 or not r[0].strip().isdigit():
                continue
            key = (r[0].strip(), r[1].strip(), r[4].strip(), r[5].strip())  # el export repite cada partida
            if key in seen:
                continue
            seen.add(key)
            g = groups.setdefault((r[0].strip(), r[i_dep].strip()), [])
            g.append((num(r[7]), num(r[i_imp])))
        for (acc, dep), items in groups.items():
            if not dep:
                continue
            pcts = collections.defaultdict(lambda: [0, 0.0])
            sin = 0
            for p, imp in items:
                if p > 0:
                    pcts[p][0] += 1
                    pcts[p][1] += imp
                else:
                    sin += 1
            if pcts:
                best = max(pcts, key=lambda p: (pcts[p][0], pcts[p][1]))
                others = ';'.join('%g' % p for p in sorted(pcts) if p != best)
            else:
                best, others = '', ''
            out.writerow([cid, acc, dep, ('%g' % best) if best != '' else '', len(items), others, sin])


if __name__ == '__main__':
    main(sys.argv[1])
