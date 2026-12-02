env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
from collections import Counter
P=env['product.template'].with_context(active_test=False)
print('sin categoria', P.search_count([('categ_id','=',False)]), 'total',P.search_count([]))
print('company_id restr:',Counter(P.search([]).mapped(lambda p:p.company_id.id)))
for cid in (1,2,3):
    c=env['res.company'].browse(cid)
    cnt=Counter()
    for p in P.with_company(c).search([]):
        a=p._get_product_accounts()
        cnt[(a['income'].code if a['income'] else None, a['expense'].code if a['expense'] else None)]+=1
    print('cía',cid,cnt.most_common(8))
for n in ('informátic','eléctric','electric','informatic'):
    print(n,[(p.id,p.name,p.active) for p in P.search([('name','ilike',n)]) if p.can_be_expensed or p.purchase_ok][:6])
x=env['ir.model.data'].search([('model','=','product.product'),('module','=','hr_expense')])
print('xmlids hr_expense',[(d.name,d.res_id) for d in x])
x=env['ir.model.data'].search([('model','=','product.template'),('res_id','in',[35683,35684,35685,35686,35687])])
print('xml tmpl',[(d.module,d.name,d.res_id) for d in x])
print('sii journal fields',[f for f in env['account.journal']._fields if 'sii' in f])
for cid in (1,2,3):
    c=env['res.company'].browse(cid)
    print('cia',cid,'dif cambio',c.income_currency_exchange_account_id.with_company(c).code,c.expense_currency_exchange_account_id.with_company(c).code)
    ac=env['account.account'].with_company(c).search([('code','=','600000999'),('company_ids','in',cid)])
    print('  600000999 apuntes',env['account.move.line'].search_count([('account_id','in',ac.ids)]))
    for cd in ('600000100','600000200','600000300','600000777','600001000','700001000','300000000','629000030','700000000','310000000','624000000','631000000','623300000','628300000'):
        ac=env['account.account'].with_company(c).search([('code','=',cd),('company_ids','in',cid)])
        cr.execute("select count(*),coalesce(sum(debit-credit),0) from account_move_line where account_id=%s and parent_state<>'cancel'",(ac.id,))
        print('  ',cd,ac.id,cr.fetchone())
print('--- empleados')
E=env['hr.employee'].with_context(active_test=False).sudo()
print('empleados',E.search_count([]),'activos',E.search_count([('active','=',True)]))
for e in E.search([]):
    wc=e.work_contact_id
    cr.execute("select count(*),coalesce(sum(balance),0) from account_move_line l join account_account a on a.id=l.account_id where l.partner_id=%s and a.account_type='liability_payable' and l.parent_state='posted'",(wc.id or 0,))
    print('EMP',e.id,e.name,e.company_id.id,e.active,'wc',wc.id,[ (c, wc.with_company(c).property_account_payable_id.code) for c in (1,2,3)],cr.fetchone())
