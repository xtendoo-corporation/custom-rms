f=env['account.fiscal.position'].browse(33)
t=env['account.tax'].browse(171)
print('Extra-community maps 21% G ->', f.map_tax(t).mapped('name'), 'EU:', env['account.fiscal.position'].browse(32).map_tax(t).mapped('name'))
for n in ['0% G','0% EX G','21% EX G','21% EX IG','0% EX S']:
    x=env['account.tax'].search([('name','=',n),('type_tax_use','=','purchase'),('company_id','=',1)],limit=1)
    print(n, x.id, [ (l.repartition_type, l.tag_ids.mapped('name')) for l in x.invoice_repartition_line_ids])
m=env['account.move'].browse(41); print('FORM int', [(l.name[:30], l.tax_ids.mapped('name')) for l in m.invoice_line_ids])
