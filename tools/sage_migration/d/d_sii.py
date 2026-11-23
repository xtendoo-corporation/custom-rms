# D5 · SII OCA (l10n_es_aeat_sii_oca) en RMS (1) y ET (2) SOLO en pruebas, SIN certificado y SIN conexión a la AEAT.
# RJB y el resto: SII desactivado. No se tocan certificados ni se envía nada (sii_method manual, crons a 0).
import csv, glob
AGENCY = env['aeat.tax.agency'].search([('name', 'ilike', 'espa')], limit=1)
rep['agencia'] = AGENCY.name
rep['companias'] = {}
for c in env['res.company'].search([]):
    want = c.id in (1, 2)
    vals = {'sii_enabled': want}
    if want:
        vals.update({'sii_test': True, 'sii_method': 'manual', 'sii_period': 'monthly', 'tax_agency_id': AGENCY.id})
    ch = {k: v for k, v in vals.items() if (c[k].id if hasattr(c[k], 'id') else c[k]) != v}
    if ch:
        c.write(ch)
    rep['companias'][c.id] = {'nombre': c.name, 'cambios': list(ch), 'sii_enabled': c.sii_enabled}
# claves de régimen en las posiciones fiscales de 1 y 2 (solo si están vacías), desde la plantilla del módulo
src = glob.glob('/opt/odoo/custom/src/**/l10n_es_aeat_sii_oca/data/template/account.fiscal.position-es_common.csv', recursive=True)[0]
rows = list(csv.DictReader(open(src, encoding='utf-8')))
n_set = n_ok = n_miss = 0
for cid in (1, 2):
    for r in rows:
        fp = env.ref('account.%d_%s' % (cid, r['id']), raise_if_not_found=False)
        if not fp:
            n_miss += 1; continue
        v = {}
        for f in ('sii_registration_key_sale', 'sii_registration_key_purchase'):
            k = env.ref(r[f], raise_if_not_found=False) if r.get(f) else False
            if k and not fp[f]:
                v[f] = k.id
        if not fp.aeat_active:
            v['aeat_active'] = True
        if v:
            fp.write(v); n_set += 1
        else:
            n_ok += 1
rep['posiciones_fiscales'] = {'actualizadas': n_set, 'ya_correctas': n_ok, 'no_encontradas': n_miss}
rep['certificados'] = {'l10n.es.aeat.certificate': env['l10n.es.aeat.certificate'].search_count([]) if 'l10n.es.aeat.certificate' in env else 'n/a'}
crons = env['ir.cron'].with_context(active_test=False).search([('active', '=', True), '|', '|', ('cron_name', 'ilike', 'sii'), ('cron_name', 'ilike', 'aeat'), ('cron_name', 'ilike', 'l10n_es')])
if crons:
    rep['crons_desactivados'] = crons.mapped('cron_name')
    crons.write({'active': False})   # local: nada se envía a la AEAT
rep['crons_activos'] = env['ir.cron'].search_count([('active', '=', True)])
rep['pendiente'] = ['Certificados .p12 de RMS y ET (+clave) por canal seguro', 'sii_start_date (fecha de alta en SII)', 'Método de descripción de operación',
                    'Confirmar 036: solo RMS y ET', 'Criterio F5/DUA (ver rms-sii-comparativa.md)', 'Salida de red a AEAT (prewww1) y cron de envío en pruebas/producción']
finish()
