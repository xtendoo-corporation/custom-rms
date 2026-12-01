# Verifica #22 (rollback): gasto de empleado (hr.expense) completo hasta el pago, con los usuarios reales.
import datetime
res = []
def chk(n, c): res.append(bool(c)); print(('OK  ' if c else 'FALLA ') + n)
co = env['res.company'].browse(1); E0 = env
def U(uid): return E0(user=uid, context=dict(E0.context, allowed_company_ids=[1]))
MARIA = 35; emp = E0['hr.employee'].sudo().browse(19); JAVI = emp.user_id.id
JORGE = E0['hr.employee'].sudo().search([('name', '=', 'Jorge Benítez')], limit=1).user_id.id
bank = E0['account.journal'].sudo().search([('company_id', '=', 1), ('type', '=', 'bank')], order='id', limit=1)
hotel = E0['product.product'].sudo().with_company(co).search([('name', '=', 'Hotel'), ('can_be_expensed', '=', True)], limit=1)
cc = lambda l: l.account_id.with_company(co).code

def flujo(modo, con_aprobador):
    sp = E0.cr.savepoint()
    try:
        ex = U(JAVI)['hr.expense'].create({'name': 'Hotel (prueba)', 'employee_id': emp.id, 'product_id': hotel.id, 'total_amount_currency': 110.0, 'payment_mode': modo, 'date': datetime.date(2026, 12, 1)})
        chk('%s: gasto creado con cuenta 629000003 e IVA 10%% S (base 100)' % modo, cc(ex) == '629000003' and ex.tax_ids.name == '10% S' and abs(ex.untaxed_amount_currency - 100) < .01)
        if con_aprobador:
            ex.sudo().manager_id = JORGE
        ex.action_submit()
        if con_aprobador:
            chk('%s: enviado queda pendiente de aprobar' % modo, ex.state == 'submitted')
        ex = U(MARIA)['hr.expense'].browse(ex.id)
        if ex.state == 'submitted':
            ex.action_approve()
        chk('%s: aprobado' % modo, ex.state == 'approved')
        if modo == 'own_account':
            r = ex.action_post()
            U(MARIA)['hr.expense.post.wizard'].with_context(**r['context']).browse(r['res_id']).action_post_entry()
            ex = ex.browse(ex.id); mv = ex.account_move_id
            lines = {cc(l): round(l.balance, 2) for l in mv.line_ids}
            chk('%s: asiento Dr 629000003 100 / Dr 472000000 10 / Cr 410000000 110 (partner = empleado)' % modo, mv.state == 'posted' and lines == {'629000003': 100.0, '472000000': 10.0, '410000000': -110.0} and mv.partner_id.id == emp.work_contact_id.id)
            wiz = U(MARIA)['account.payment.register'].with_context(active_model='account.move', active_ids=mv.ids).create({'journal_id': bank.id})
            wiz.action_create_payments()
            ex = ex.browse(ex.id)
            chk('%s: pagado desde banco, gasto pasa a pagado/en pago y la deuda con el empleado queda a 0' % modo, ex.state in ('paid', 'in_payment') and ex.account_move_id.payment_state in ('paid', 'in_payment') and abs(sum(ex.account_move_id.line_ids.filtered(lambda l: cc(l) == '410000000').mapped('amount_residual'))) < .01)
        else:
            ex.action_post(); ex = ex.browse(ex.id)
            lines = {cc(l): round(l.balance, 2) for l in ex.account_move_id.line_ids}
            chk('%s: pago de empresa contabilizado Dr 629 100 / Dr 472 10 / Cr banco 110' % modo, ex.state in ('paid', 'in_payment') and lines.get('629000003') == 100.0 and lines.get('472000000') == 10.0 and sum(v for k, v in lines.items() if k.startswith('57')) == -110.0)
    except Exception as e:
        chk('%s: flujo sin errores (%s)' % (modo, str(e).strip().splitlines()[0][:150]), False)
    finally:
        sp.rollback()

flujo('own_account', False); flujo('own_account', True); flujo('company_account', False)
env.cr.rollback()
print('RESULTADO:', 'TODO OK (%d/%d)' % (sum(res), len(res)) if all(res) else 'HAY FALLOS (%d/%d)' % (sum(res), len(res)))
