T=env['account.tax']
print('--taxes cia1 (id name use amount)')
for t in T.search([('company_id','=',1),('active','=',True)]): 
    if t.type_tax_use in('purchase','sale') and (t.amount_type!='group' or 1): print(t.id,t.name[:55],t.type_tax_use[0],t.amount, t.amount_type[0])
