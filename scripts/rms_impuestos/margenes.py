"""Margenes (31): sale_margin + account_invoice_margin ya instalados en la copia. Prueba con pedido real de producto con coste. IDEMPOTENTE por client_order_ref."""
E = env
P = E['product.product'].with_company(1)
cand = P.search([('standard_price','>',20),('list_price','>',50),('sale_ok','=',True),('type','=','consu'),('default_code','!=',False),('active','=',True)], limit=4000)
prods = cand.filtered(lambda p: p.list_price > p.standard_price * 1.2 and p.list_price < 3000)[:3]
for p in prods: print('prod', p.default_code, p.name[:30], 'coste', p.standard_price, 'venta', p.list_price, 'cat', p.categ_id.name, 'costing', p.categ_id.property_cost_method)
cust = E['res.partner'].search([('name','=','ACUSTIC MENORCA S.L.')], limit=1)
so = E['sale.order'].with_company(1).search([('client_order_ref','=','ENSAYO-MARGEN-2')], limit=1)
if not so:
    so = E['sale.order'].with_company(1).create({'partner_id': cust.id, 'client_order_ref': 'ENSAYO-MARGEN-2', 'company_id': 1,
        'order_line': [(0,0,{'product_id': p.id, 'product_uom_qty': q}) for p, q in zip(prods, (2,1,3))]})
so.action_confirm() if so.state in ('draft','sent') else None
print('PEDIDO', so.name, 'total', so.amount_untaxed, 'margen', so.margin, 'margen %', round(so.margin_percent*100,2))
for l in so.order_line: print('   ', l.product_id.default_code, 'qty', l.product_uom_qty, 'precio', l.price_unit, 'coste(purchase_price)', l.purchase_price, 'margen', l.margin, round(l.margin_percent*100,1),'%')
inv = so.invoice_ids.filtered(lambda i: i.state != 'cancel')[:1]
if not inv:
    inv = so._create_invoices(); inv.action_post()
print('FACTURA', inv.name, inv.state, {f: inv[f] for f in inv._fields if 'margin' in f and not callable(inv[f])})
for l in inv.invoice_line_ids: print('   linea', l.product_id.default_code, {f: l[f] for f in l._fields if 'margin' in f or f=='purchase_price'})
print('modelos informe margen:', [m for m in E if 'margin' in m][:8])
E.cr.commit()
