env.cr.execute("SET TRANSACTION READ ONLY")
p=env['product.template'].browse(47989)
print({f:(getattr(p,f).display_name if hasattr(getattr(p,f),'display_name') else getattr(p,f)) for f in ('name','default_code','type','categ_id','sale_ok','purchase_ok','can_be_expensed','list_price','standard_price','uom_id','company_id','is_storable','invoice_policy','landed_cost_ok','service_type')})
for c in (1,2,3):
    print(c,'tax compra',p.with_company(c).supplier_taxes_id.mapped(lambda t:(t.id,t.name,t.company_id.id)),'tax venta',p.with_company(c).taxes_id.mapped('name'))
print('tags',p.product_tag_ids.mapped('name'))
p=env['product.template'].browse(35683)
print('viaje hist',env['account.move.line'].search_count([('product_id.product_tmpl_id','=',35683)]),'expenses',env['hr.expense'].search_count([('product_id.product_tmpl_id','=',35683)]))
for pid in (35683,35684,35685,35686,35687,35676,35677):
    print(pid,'expenses',env['hr.expense'].with_context(active_test=False).search_count([('product_id.product_tmpl_id','=',pid)]))
for t in env['account.tax'].search([('type_tax_use','=','purchase'),('company_id','=',1),('name','ilike','21')]): print(t.id,t.name,t.amount,t.active)
for fp in env['account.fiscal.position'].search([('company_id','=',1)]): print('FP',fp.id,fp.name)
