"""349 4T y 390 anual de RMS en la copia. IDEMPOTENTE."""
import base64
cp = env['res.company'].browse(1)
def exportar(r):
    try:
        w = env['l10n.es.aeat.report.export_to_boe'].with_context(active_id=r.id, active_model=r._name).create({}); w.action_get_file()
        raw = base64.b64decode(w.data).decode('latin-1'); return '%s %d car.; %s' % (w.name, len(raw), raw[:30])
    except Exception as e: return 'export FALLO ' + str(e)[:250]
R = env['l10n.es.aeat.mod349.report'].with_company(1)
print('349 required:', [f for f,v in R._fields.items() if v.required and not v.default][:12])
r = R.search([('company_id','=',1),('year','=',2026),('period_type','=','4T'),('contact_name','=','Ensayo Jorge')], limit=1)
if not r:
    r = R.create({'company_id':1,'company_vat':cp.vat,'year':2026,'period_type':'4T','date_start':'2026-10-01','date_end':'2026-12-31','contact_name':'Ensayo Jorge','contact_phone':'955542111','statement_type':'N','support_type':'T'})
r.button_calculate()
print('=== 349 4T', r.name, r.state, {f: getattr(r,f) for f in ('total_partner_records','total_partner_records_amount','total_partner_refunds','total_partner_refunds_amount') if f in r._fields})
for p in r.partner_record_ids: print('   partner A/E:', p.operation_key, p.partner_id.name, p.partner_vat, p.total_operation_amount)
for p in r.partner_refund_ids: print('   rect:', p.operation_key, p.partner_id.name, p.total_operation_amount)
print('  ', exportar(r))
# 390
R3 = env['l10n.es.aeat.mod390.report'].with_company(1)
r3 = R3.search([('company_id','=',1),('year','=',2026),('contact_name','=','Ensayo Jorge')], limit=1)
if not r3:
    d = {'company_id':1,'company_vat':cp.vat,'year':2026,'period_type':'0A','date_start':'2026-01-01','date_end':'2026-12-31','contact_name':'Ensayo Jorge','contact_phone':'955542111','statement_type':'N','support_type':'T'}
    r3 = R3.create(d)
r3.button_calculate()
print('=== 390', r3.name, r3.state)
for l in r3.tax_line_ids.sorted(lambda x: x.field_number):
    if l.amount: print('  [%s] %.2f  %s' % (l.field_number, l.amount, (l.name or '')[:55]))
print('  ', exportar(r3))
env.cr.commit()
