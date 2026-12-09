#!/usr/bin/env python3
"""Mapeo versionado de las decisiones sobre los avisos de datos de Sage (revisión de Jorge, 23-nov) -> mapeo/mapeo_avisos_jorge.csv

Uso (en el host):  python3 -I avisos_mapeo.py REVISADO.csv [ORIGINAL.csv] [SALIDA.csv]
  REVISADO.csv  avisos_datos_sage_revisado_jorge_23nov.csv (utf-8-sig, ';', saltos CR/CRLF mezclados; col. I = Acción)
  ORIGINAL.csv  avisos_datos_sage.csv sin revisar (opcional; solo para dejar el NIF original y ver qué cambió Jorge)
Una fila por aviso (545). Clave de carga: (origen, codigo_sage, rol); una cuenta puede tener varios avisos y partners.py
los resuelve con una precedencia. No lleva nombres de terceros; el NIF revisado sí (es el dato a cargar).

Acción normalizada (columna `accion`):
  eliminar          «Eliminar, no importar»      -> no se importa
  dejar_sin_cif     «Dejar sin CIF»              -> tercero sin NIF y sin IBAN
  cargar_sin_cif    «Cargar sin cif»             -> tercero sin NIF
  volver_a_cargar   «Volver a cargar»            -> NIF revisado (col. F), normalizado (espacios, '.' ',' finales)
  cif_ok            «Cif OK»                     -> NIF tal cual, sin validar (si Odoo lo rechaza va a una lista aparte)
  los_dos_correctos / no_veo_duplicado           -> consultas: se cargan los dos, separados
"""
import csv, io, os, re, sys

ACC = {'eliminar, no importar': 'eliminar', 'dejar sin cif': 'dejar_sin_cif', 'cargar sin cif': 'cargar_sin_cif',
       'volver a cargar': 'volver_a_cargar', 'cif ok': 'cif_ok', 'los dos son correctos': 'los_dos_correctos',
       'no veo el duplicado': 'no_veo_duplicado'}
HEAD = ['origen', 'codigo_sage', 'rol', 'tipo_aviso', 'accion_jorge', 'accion', 'nif_original', 'nif_revisado',
        'nif_a_cargar', 'nota_normalizacion']


def leer(path):
    t = open(path, encoding='utf-8-sig', newline='').read().replace('\r\n', '\n').replace('\r', '\n')
    return [r for r in csv.reader(io.StringIO(t), delimiter=';') if r][1:]


def limpia_nif(s):
    """Normaliza lo obvio (espacios, signos finales, mayúsculas); no inventa nada."""
    s0 = s or ''
    s1 = re.sub(r'\s+', '', s0).strip('.,;:').upper()
    nota = '' if s1 == s0 else 'normalizado %r -> %r' % (s0, s1)
    return s1, nota


def build(revisado, original=None, salida=None):
    rev = leer(revisado)
    orig = {}
    if original:
        for r in leer(original):
            orig[(r[0], r[1], r[2], r[3])] = r[5].strip()
    out = []
    for r in rev:
        a = ACC.get(re.sub(r'\s+', ' ', r[8]).strip().rstrip('.').lower())
        if not a:
            raise SystemExit('acción desconocida %r en %s/%s' % (r[8], r[0], r[2]))
        nif, nota = limpia_nif(r[5])
        out.append([r[0], r[2], r[3], r[1], r[8].strip(), a, orig.get((r[0], r[1], r[2], r[3]), ''), r[5].strip(), nif, nota])
    out.sort(key=lambda x: (x[0], x[2], x[1], x[3]))
    if salida:
        with open(salida, 'w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh, delimiter=';', lineterminator='\n')
            w.writerow(HEAD)
            w.writerows(out)
    return out


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    here = os.path.dirname(os.path.abspath(__file__))
    o = build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None,
              sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.environ.get('SAGE_MAPEO_DIR') or os.path.expanduser('~/Documentos/rms/sage/mapeo-local'), 'mapeo_avisos_jorge.csv'))
    import collections
    print('filas=%d' % len(o), dict(collections.Counter(x[5] for x in o)))
