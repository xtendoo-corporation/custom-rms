"""A2 · NIF y domicilios de las 8 compañías (mapeo/datos_sociedades.csv) -> res.company. Idempotente: solo escribe lo que difiere.
`odoo shell -d BD < company_data.py` (ver run_company_data.sh). Sin APPLY=1 simula y hace rollback.

  * vat, calle, CP, ciudad, provincia y país = domicilio FISCAL (en la compañía; res.company los guarda en su partner).
  * Domicilio social distinto del fiscal -> contacto hijo type='other', name='Domicilio social' (xmlid sage_mig.domsocial_<clave>).
  * No se toca el nombre de la compañía ni la fecha de alta.
  * Si Odoo rechaza el NIF (validación VAT) se informa (FALLO_NIF) y se escribe igualmente sin validar.
Columna `compania`: id:N (compañía existente) | xmlid:<nombre> (sage_mig.<nombre>).
Variables: SAGE_DATOS (csv `;`), SAGE_OUT (informe), APPLY.
"""
import csv, os, collections

APPLY = os.environ.get('APPLY') == '1'
SRC = os.environ['SAGE_DATOS']
OUT = os.environ.get('SAGE_OUT', '/tmp/a2_datos.csv')
Data = env['ir.model.data'].sudo()
cnt = collections.Counter()
rows = []


def company(ref):
    kind, v = ref.split(':', 1)
    if kind == 'id':
        return env['res.company'].browse(int(v)).exists()
    d = Data.search([('module', '=', 'sage_mig'), ('name', '=', v), ('model', '=', 'res.company')], limit=1)
    return env['res.company'].browse(d.res_id).exists() if d else env['res.company']


def pais_estado(cod_pais, cod_prov):
    pais = env['res.country'].search([('code', '=', cod_pais)], limit=1)
    st = env['res.country.state'].search([('country_id', '=', pais.id), ('code', '=', cod_prov)], limit=1) if cod_prov else env['res.country.state']
    assert pais and (st or not cod_prov), (cod_pais, cod_prov)
    return pais, st


def diff(rec, vals):
    out = {}
    for k, v in vals.items():
        cur = rec[k]
        cur = cur.id if hasattr(cur, 'id') else cur
        if (cur or False) != (v or False):
            out[k] = v
    return out


for r in csv.DictReader(open(SRC, encoding='utf-8'), delimiter=';'):
    key = r['clave']
    c = company(r['compania'])
    if not c:
        rows.append([key, '', 'FALTA_COMPANIA', r['compania'], ''])
        cnt['falta_compania'] += 1
        continue
    pais, st = pais_estado(r['pais'], r['provincia'])
    base = dict(street=r['calle'], zip=r['cp'], city=r['ciudad'], state_id=st.id, country_id=pais.id)
    w = diff(c, base)
    if w:
        c.write(w)
        cnt['direccion_actualizada'] += 1
        rows.append([key, c.id, 'DIRECCION', ','.join(sorted(w)), ''])
    if (c.vat or '') not in (r['vat'], 'ES' + r['vat']):      # Odoo guarda el VAT con prefijo de país
        try:
            with env.cr.savepoint():
                c.write({'vat': r['vat']})
            cnt['vat_actualizado'] += 1
            rows.append([key, c.id, 'VAT', r['vat'], ''])
        except Exception as e:
            cnt['vat_rechazado'] += 1
            rows.append([key, c.id, 'FALLO_NIF', r['vat'], str(e).replace('\n', ' ')[:160]])
            c.partner_id.with_context(no_vat_validation=True).write({'vat': r['vat']})
    # domicilio social distinto del fiscal -> contacto hijo 'other'
    xn = 'domsocial_' + key
    d = Data.search([('module', '=', 'sage_mig'), ('name', '=', xn), ('model', '=', 'res.partner')], limit=1)
    ch = env['res.partner'].with_context(active_test=False).browse(d.res_id).exists() if d else env['res.partner']
    if r['social_calle']:
        sp, ss = pais_estado(r['pais'], r['social_provincia'])
        sv = dict(name='Domicilio social', type='other', parent_id=c.partner_id.id, street=r['social_calle'], zip=r['social_cp'],
                  city=r['social_ciudad'], state_id=ss.id, country_id=sp.id, company_id=False, active=True)
        if not ch:
            ch = env['res.partner'].create(sv)
            Data.create({'module': 'sage_mig', 'name': xn, 'model': 'res.partner', 'res_id': ch.id, 'noupdate': True})
            cnt['domicilio_social_creado'] += 1
            rows.append([key, c.id, 'DOMICILIO_SOCIAL', 'creado', r['social_calle']])
        else:
            w = diff(ch, sv)
            if w:
                ch.write(w)
                cnt['domicilio_social_actualizado'] += 1
                rows.append([key, c.id, 'DOMICILIO_SOCIAL', 'actualizado', ','.join(sorted(w))])
    elif ch and ch.active:
        ch.active = False                       # ya no difiere del fiscal
        cnt['domicilio_social_archivado'] += 1
    print('RESULT %s company=%s vat=%s calle=%s cp=%s ciudad=%s prov=%s social=%s' % (
        key, c.id, c.vat, c.street, c.zip, c.city, c.state_id.code, ch.street if ch and ch.active else '-'))
print('COUNT', dict(cnt))
with open(OUT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['clave', 'company_id', 'accion', 'detalle', 'nota']] + rows)
print('DETAIL %s' % OUT)
if APPLY:
    env.cr.commit(); print('COMMITTED')
else:
    env.cr.rollback(); print('ROLLBACK (simulación; APPLY=1 para aplicar)')
