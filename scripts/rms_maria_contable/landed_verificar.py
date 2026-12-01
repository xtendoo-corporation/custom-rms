# Verifica #19 (rollback): coste medio en categorías reales, landed costs por peso/volumen, USD, rectificativa, asiento según valoración.
import datetime
res = []
def chk(n, c): res.append(bool(c)); print(('OK  ' if c else 'FALLA ') + n)
co = env['res.company'].browse(1)
env = env(context=dict(env.context, allowed_company_ids=[1]))
Cat = env['product.category'].sudo().with_company(co)
chk('todas las categorías de RMS en coste medio', not Cat.search([('property_cost_method', '!=', 'average')]))
chk('categorías de ET (cía 2) en coste medio', not env['product.category'].sudo().with_company(2).search([('property_cost_method', '!=', 'average')]))
ar = env['product.product'].sudo().with_company(co).search([('name', '=', 'Aranceles aduaneros'), ('landed_cost_ok', '=', True)], limit=1)
pl = env['product.product'].sudo().with_company(co).search([('name', '=', 'Impuesto al plástico'), ('landed_cost_ok', '=', True)], limit=1)
chk('productos Aranceles→600000100 y Plástico→600000300', ar.with_company(co).property_account_expense_id.code == '600000100' and pl.with_company(co).property_account_expense_id.code == '600000300')
today = datetime.date(2026, 12, 1)
supplier = env['res.partner'].sudo().search([('supplier_rank', '>', 0), ('country_id.code', '=', 'ES')], limit=1)
usd = env.ref('base.USD')
cat = Cat.search([('complete_name', '=', '3KW / General')], limit=1)

def run(valuation, split, currency=None, refund=False):
    sp = env.cr.savepoint()
    try:
        cat.property_valuation = valuation
        if valuation == 'real_time':
            cat.property_stock_valuation_account_id = env['account.account'].sudo().with_company(co).search([('company_ids', 'in', 1), ('code', '=', '310000000')], limit=1)
        mk = lambda n, w, v: env['product.product'].sudo().with_company(co).create({'name': n, 'is_storable': True, 'type': 'consu', 'categ_id': cat.id, 'weight': w, 'volume': v, 'standard_price': 100.0})
        pa, pb = mk('ZZ A', 1.0, 0.1), mk('ZZ B', 3.0, 0.3)
        po = env['purchase.order'].sudo().with_company(co).create({'partner_id': supplier.id, 'order_line': [
            (0, 0, {'product_id': pa.id, 'product_qty': 10, 'price_unit': 100.0}), (0, 0, {'product_id': pb.id, 'product_qty': 10, 'price_unit': 100.0})]})
        po.button_confirm(); pick = po.picking_ids
        for m in pick.move_ids: m.quantity = m.product_uom_qty
        pick.button_validate()
        po.action_create_invoice(); b = po.invoice_ids; b.write({'invoice_date': today, 'ref': 'F-PR'}); b.action_post()
        vals = {'move_type': 'in_refund' if refund else 'in_invoice', 'partner_id': supplier.id, 'invoice_date': today, 'ref': 'COSTES',
                'invoice_line_ids': [(0, 0, {'product_id': ar.id, 'quantity': 1, 'price_unit': 400.0, 'is_landed_costs_line': True}),
                                     (0, 0, {'product_id': pl.id, 'quantity': 1, 'price_unit': 40.0, 'is_landed_costs_line': True})]}
        if currency: vals['currency_id'] = currency.id
        cb = env['account.move'].sudo().with_company(co).create(vals); cb.action_post()
        lc = env['stock.landed.cost'].browse(cb.button_create_landed_costs()['res_id']).sudo()
        lc.write({'picking_ids': [(6, 0, pick.ids)]})
        lc.cost_lines.write({'split_method': split})
        lc.compute_landed_cost(); lc.button_validate(); env.invalidate_all()
        adj = {a.product_id.name: round(a.additional_landed_cost, 2) for a in lc.valuation_adjustment_lines if a.cost_line_id.product_id == ar}
        out = {'total': round(lc.amount_total, 2), 'aranceles': adj, 'coste_A': round(pa.with_company(co).standard_price, 2), 'coste_B': round(pb.with_company(co).standard_price, 2),
               'asiento': [(l.account_id.with_company(co).code, round(l.balance, 2)) for l in lc.account_move_id.line_ids] if lc.account_move_id else None, 'state': lc.state}
        return out
    except Exception as e:
        return {'error': str(e).strip().splitlines()[0][:200]}
    finally:
        sp.rollback()

r = run('periodic', 'by_weight'); print('   peso/periódica:', r)
chk('aranceles por peso (A 1/4, B 3/4 de 400) y coste medio sube', r.get('aranceles') == {'ZZ A': 100.0, 'ZZ B': 300.0} and r['coste_A'] > 100 and r['coste_B'] > r['coste_A'])
chk('valoración periódica: sin asiento de landed cost', r.get('asiento') is None and r.get('state') == 'done')
r = run('periodic', 'by_volume'); print('   volumen:', r)
chk('aranceles por volumen (A 1/4, B 3/4)', r.get('aranceles') == {'ZZ A': 100.0, 'ZZ B': 300.0})
r = run('real_time', 'by_weight'); print('   peso/automática:', r)
chk('valoración automática: asiento Dr 310 / Cr 600000100 y 600000300', r.get('asiento') and any(c == '600000100' and b < 0 for c, b in r['asiento']) and any(c == '600000300' and b < 0 for c, b in r['asiento']) and any(c == '310000000' and b > 0 for c, b in r['asiento']))
r = run('periodic', 'by_weight', currency=usd); print('   factura de costes en USD:', r)
chk('factura de costes en USD: total en EUR convertido (≠ 440)', 'error' not in r and r['total'] != 440.0 and r['state'] == 'done')
r = run('periodic', 'by_weight', refund=True); print('   rectificativa de costes:', r)
chk('rectificativa de factura de costes: landed cost negativo y coste medio baja', 'error' not in r and r['total'] < 0 and r['coste_A'] < 100)
env.cr.rollback()
print('RESULTADO:', 'TODO OK (%d/%d)' % (sum(res), len(res)) if all(res) else 'HAY FALLOS (%d/%d)' % (sum(res), len(res)))
