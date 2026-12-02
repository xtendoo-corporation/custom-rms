"""Valoracion de existencias (32), solo informe: valor de stock por producto/categoria y cuadre con la cuenta de existencias."""
E = env
print('modelos valoracion:', [m for m in E if 'valuation' in m or m in ('stock.quant','product.value')][:10])
c = E['res.company'].browse(1)
print('cia1 account_stock_valuation_id', c.account_stock_valuation_id.code, '| metodo coste categorias:', {k: n for k, n in E['product.category']._read_group([], ['property_cost_method'], ['__count'])} if False else '')
g = E['product.category']._read_group([], ['property_cost_method'], ['__count']); print('metodos de coste por categoria:', [(a, n) for a, n in g])
g = E['product.category']._read_group([], ['property_valuation'], ['__count']); print('valoracion contable por categoria:', [(a, n) for a, n in g])
Q = E['stock.quant'].with_company(1)
qs = Q.search([('location_id.usage','=','internal'),('company_id','=',1)])
print('quants internos', len(qs), 'cantidad', sum(qs.mapped('quantity')))
val = 0.0
for q in qs: val += q.quantity * (q.product_id.with_company(1).standard_price or 0)
print('valor a coste estandar (cantidad x coste ficha):', round(val,2))
if 'value' in Q._fields: print('stock.quant.value total:', round(sum(qs.mapped('value')),2))
for code in ('300000000','310000000'):
    a = E['account.account'].with_company(1).search([('code','=',code),('company_ids','in',1)], limit=1)
    g = E['account.move.line']._read_group([('company_id','=',1),('parent_state','=','posted'),('account_id','=',a.id)], [], ['balance:sum'])
    print('mayor', code, a.name[:30], round(g[0][0] or 0,2))
top = sorted(qs, key=lambda q: -(q.quantity * (q.product_id.standard_price or 0)))[:5]
print('top 5 por valor:', [(q.product_id.default_code, q.quantity, q.product_id.standard_price) for q in top])
print('ajustes inventario de valor (menu):', [m.complete_name for m in E['ir.ui.menu'].search([('complete_name','ilike','Valuation')])][:5], [m.complete_name for m in E['ir.ui.menu'].search([('name','ilike','Valoraci')])][:5])
print('metodo valoracion contable stock_account:', 'automated' in str(E['product.category']._fields['property_valuation'].selection))
