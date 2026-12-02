print('hs.code', env['hs.code'].search_count([]), 'transaction', env['intrastat.transaction'].search_count([]), 'transport', env['intrastat.transport_mode'].search_count([]) if 'intrastat.transport_mode' in env else '-', 'region', env['intrastat.region'].search_count([]) if 'intrastat.region' in env else '-')
c = env['res.company'].browse(1)
print({f:c[f] for f in c._fields if 'intrastat' in f})
D = env['intrastat.product.declaration']
print('decl existentes', D.search_count([]))
print([ (f,v.type, v.required) for f,v in D._fields.items() if v.required and not v.default][:12])
print([m for m in dir(D) if m.startswith(('action','generate','_gather'))][:25])
for code in ['85176200','85439090','85182200']:
    print(code, env['hs.code'].search([('local_code','=like',code+'%')], limit=2).mapped('local_code'))
print([f for f in env['product.template']._fields if 'intrastat' in f or 'hs_code' in f or 'origin_country' in f])
print('transacciones', env['intrastat.transaction'].search([], limit=6).mapped(lambda t: (t.code, t.description[:25])))
