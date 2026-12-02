cs = env['res.company'].search([])
for c in cs: print(c.id, c.name, c.vat, c.currency_id.name)
for m in ['rms_sii_defaults','rms_dua','sale_margin','account_move_template','commission_oca']:
    r = env['ir.module.module'].search([('name','like',m)]); print(m, [(x.name,x.state) for x in r])
print(env['account.move'].search_count([('state','=','posted'),('move_type','in',['in_invoice','out_invoice'])]))
