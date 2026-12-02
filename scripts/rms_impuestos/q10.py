for m in ('sale.report','account.invoice.report'):
    print(m, [f for f in env[m]._fields if 'margin' in f])
g = env['sale.report'].read_group([('order_reference','like','sale.order,')] if False else [], ['margin:sum','price_subtotal:sum'], ['product_id'], limit=5, orderby='margin desc')
print('sale.report por producto (top margen):', [(x['product_id'][1][:25], round(x['margin'],2)) for x in g if x.get('product_id')][:5])
print('menus:', [m.complete_name for m in env['ir.ui.menu'].search([('name','ilike','margin')])][:5])
print('grupo margen:', env['res.groups'].search([('name','ilike','margin')]).mapped('full_name'))
