import os
cp = env['res.company'].browse(1)
R = env['l10n.es.aeat.mod303.report'].with_company(1)
PER = os.environ.get('PER','4T'); COMMIT=os.environ.get('COMMIT','0')=='1'
def gen(per):
    old = R.search([('company_id','=',1),('year','=',2026),('period_type','=',per),('name','like','ENSAYO%')]) if 'name' in R._fields else R.browse()
    ds,de={'4T':('2026-10-01','2026-12-31'),'3T':('2026-07-01','2026-09-30')}[per]
    r = R.create({'company_id':1,'company_vat':cp.vat,'year':2026,'period_type':per,'date_start':ds,'date_end':de,
        'contact_name':'Ensayo Jorge','contact_phone':'955542111','statement_type':'N','support_type':'T','exonerated_390':'2'})
    r.button_calculate()
    return r
r = gen(PER)
print('REPORT', r.name, r.period_type, r.date_start, r.date_end, r.state, 'resultado', r.resultado_liquidacion)
for l in r.tax_line_ids.sorted(lambda x:x.field_number):
    if l.amount or l.base_amount if hasattr(l,'base_amount') else l.amount: print('  [%s] %s  amount=%.2f' % (l.field_number, (l.name or '')[:60], l.amount))
print('casillas relevantes:', {k:getattr(r,k) for k in ['casilla_27','casilla_45','casilla_46','casilla_64','casilla_65','casilla_69','casilla_71','total_devengado','total_deducible'] if k in r._fields})
if COMMIT: env.cr.commit()
else: env.cr.rollback()
