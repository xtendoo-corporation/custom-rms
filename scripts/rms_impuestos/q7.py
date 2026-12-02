import re
D = env['intrastat.product.declaration']
for d in D.search([('year','=','2026'),('month','=','11')]):
    print(d.declaration_type, d.action, d.state, re.sub('<[^>]+>',' ', d.note or '')[:900])
    for l in d.computation_line_ids: print({f: (l[f].display_name if hasattr(l[f],'display_name') else l[f]) for f in ('invoice_id','hs_code_id','amount_company_currency','amount_accessory_cost_company_currency','weight','suppl_unit_qty','intrastat_unit_id','transaction_id','src_dest_country_id','src_dest_country_code','product_origin_country_id','transport_id') if f in l._fields})
print([f for f in env['intrastat.product.computation.line']._fields][:60])
print(env['account.move'].search([('invoice_origin','=','ENSAYO-IMP-10')]).intrastat_fiscal_position)
