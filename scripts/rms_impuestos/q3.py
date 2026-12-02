P=env['res.partner']
for n in ['3KW','Acústica Ilustrada','TUMULOG','Abades','ALTIUS','UPS','United Parcel','Juan Guerrero','Wenceslao','Rivera Min','Gesternova','Amazon','Shenzhen','Luminex','DiGiCo','Meyer Sound','AEAT','Agencia Estatal']:
    for p in P.search([('name','ilike',n)],limit=6): print(n,'|',p.id,p.name,p.vat,p.country_id.code,p.company_id.id, p.property_account_payable_id.code)
print('--products')
for c in ['GTO-TRP','GTO-HOTEL','GTO-PROF','GTO-INFO','GTO-ELEC','GTO-ALQ','DUA21','GTO-OTROS','EXP_GEN']:
    for p in env['product.product'].search([('default_code','=',c)]): print(c,p.id,p.name,p.property_account_expense_id.code or p.categ_id.property_account_expense_categ_id.code, p.supplier_taxes_id.filtered(lambda t:t.company_id.id==1).mapped('name'))
print('--accts')
for a in env['account.account'].search([('company_ids','in',1),'|','|','|',('code','=like','6210%'),('code','=like','6000%'),('code','=like','4751%'),('code','=like','4750%')]): print(a.code,a.name)
for cur in ['GBP','USD']: print(cur, env['res.currency'].search([('name','=',cur)]).rate_ids[:1].rate if env['res.currency'].search([('name','=',cur)]) else None, env['res.currency'].search([('name','=',cur)]).active)
