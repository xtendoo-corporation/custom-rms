"""111, 115, 349, 390 de RMS en la copia (IDEMPOTENTE: reutiliza informes 'Ensayo Jorge'). Imprime casillas y export BOE."""
import base64
cp = env['res.company'].browse(1)
PER = {'1T':('01-01','03-31'),'2T':('04-01','06-30'),'3T':('07-01','09-30'),'4T':('10-01','12-31')}
def exportar(r):
    try:
        w = env['l10n.es.aeat.report.export_to_boe'].with_context(active_id=r.id, active_model=r._name).create({}); w.action_get_file()
        raw = base64.b64decode(w.data).decode('latin-1'); return '%s %d car.; %s' % (w.name, len(raw), raw[:30])
    except Exception as e: return 'export FALLO ' + str(e)[:250]
def mk(model, per, extra=None):
    R = env[model].with_company(1)
    r = R.search([('company_id','=',1),('year','=',2026),('period_type','=',per),('contact_name','=','Ensayo Jorge')], limit=1)
    if not r:
        vals = {'company_id':1,'company_vat':cp.vat,'year':2026,'period_type':per,'date_start':'2026-'+PER[per][0],'date_end':'2026-'+PER[per][1],'contact_name':'Ensayo Jorge','contact_phone':'955542111','statement_type':'N','support_type':'T'}
        vals.update(extra or {})
        r = R.create(vals)
    r.button_calculate()
    return r
def dump(r, fields):
    print('=== %s %s %s %s' % (r._name.split('.')[-2], r.period_type, r.name, r.state), {f: getattr(r, f) for f in fields if f in r._fields})
# 111
for per in ('3T','4T'):
    r = mk('l10n.es.aeat.mod111.report', per)
    dump(r, ['casilla_01','casilla_02','casilla_03','casilla_04','casilla_05','casilla_06','casilla_07','casilla_08','casilla_09','casilla_10','casilla_11','casilla_12','casilla_28','casilla_29','casilla_30'])
    print('   ', exportar(r))
# 115
for per in ('3T','4T'):
    r = mk('l10n.es.aeat.mod115.report', per)
    dump(r, ['casilla_01','casilla_02','casilla_03','casilla_04','casilla_05'])
    print('   ', exportar(r))
env.cr.commit()
