# Sonda #19 (rollback): landed costs por método de coste x valoración. No escribe nada.
import datetime
co = env['res.company'].browse(1)
env = env(context=dict(env.context, allowed_company_ids=[1]))
def AC(code): return env['account.account'].sudo().with_company(co).search([('company_ids','in',1),('code','=',code)],limit=1)
supplier = env['res.partner'].sudo().search([('supplier_rank','>',0),('country_id.code','=','ES')],limit=1)
today = datetime.date(2026,12,1)

def escenario(metodo, valoracion):
    sp = env.cr.savepoint()
    try:
        cat = env['product.category'].sudo().with_company(co).create({
            'name': 'ZZ test %s %s' % (metodo, valoracion), 'property_cost_method': metodo, 'property_valuation': valoracion,
            'property_stock_valuation_account_id': AC('310000000').id,
            'property_account_expense_categ_id': AC('600000000').id, 'property_account_income_categ_id': AC('700000000').id})
        prod = env['product.product'].sudo().with_company(co).create({'name': 'ZZ prod %s %s' % (metodo, valoracion), 'is_storable': True, 'type': 'consu',
            'categ_id': cat.id, 'weight': 2.0, 'volume': 0.5, 'standard_price': 100.0, 'list_price': 200})
        po = env['purchase.order'].sudo().with_company(co).create({'partner_id': supplier.id, 'order_line': [(0,0,{'product_id': prod.id, 'product_qty': 10, 'price_unit': 100.0})]})
        po.button_confirm()
        pick = po.picking_ids
        pick.move_ids.quantity = 10
        pick.button_validate()
        assert pick.state == 'done', pick.state
        po.action_create_invoice(); bill = po.invoice_ids; bill.write({'invoice_date': today, 'ref': 'F-PRUEBA'}); bill.action_post()
        # factura de costes: aranceles + transporte
        ar = env['product.product'].sudo().browse(49351); tr = env['product.product'].sudo().browse(49350)
        cb = env['account.move'].sudo().with_company(co).create({'move_type':'in_invoice','partner_id':supplier.id,'invoice_date':today,'ref':'COSTES-PRUEBA',
            'invoice_line_ids':[(0,0,{'product_id':ar.id,'quantity':1,'price_unit':300.0,'is_landed_costs_line':True}),
                                (0,0,{'product_id':tr.id,'quantity':1,'price_unit':120.0,'is_landed_costs_line':True})]})
        cb.action_post()
        lc = env['stock.landed.cost'].browse(cb.button_create_landed_costs()['res_id']).sudo()
        lc.write({'picking_ids':[(6,0,pick.ids)]})
        lc.compute_landed_cost()
        coste_antes = prod.with_company(co).standard_price
        print('   dbg lc_lines=%s ' % [(l.product_id.name,l.price_unit,l.split_method,l.account_id.with_company(co).code) for l in lc.cost_lines]); print('   dbg valuation=%s method=%s adjl=%s' % (prod.with_company(co).valuation, prod.with_company(co).cost_method, [(a.product_id.valuation, a.additional_landed_cost) for a in lc.valuation_adjustment_lines]))
        lc.button_validate()
        env.invalidate_all()
        am = lc.account_move_id
        return 'OK lc=%s coste_medio %s -> %s asiento=%s %s' % (lc.state, coste_antes, prod.with_company(co).standard_price, bool(am), [(l.account_id.with_company(co).code, round(l.balance,2)) for l in am.line_ids] if am else '')
    except Exception as e:
        return 'FALLA: %s' % str(e).strip().splitlines()[0][:200]
    finally:
        sp.rollback()

for m in ('standard','average','fifo'):
    for v in ('periodic','real_time'):
        print(m, v, '->', escenario(m, v))
env.cr.rollback()
