env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
R=env['res.partner'].with_context(active_test=False)
def info(p):
    out=[]
    for c in (1,2,3):
        a=p.with_company(c).property_account_payable_id
        out.append(a.code)
    cr.execute("select a.code_store->>'1',count(*),coalesce(sum(l.balance),0),count(*) filter (where not l.reconciled) from account_move_line l join account_account a on a.id=l.account_id where l.partner_id=%s and a.account_type='liability_payable' and l.parent_state='posted' group by 1",(p.id,))
    return (p.id,p.name,p.vat,p.active,p.parent_id.id,p.supplier_rank,p.company_id.id,out,cr.fetchall())
for vat in ('F05347695','137926234','A58662081','A28425270','DE239975861','B98446339','B35507276','B42854810','B41806001','ESB41806001','A82303769'):
    for p in R.search([('vat','ilike',vat[-9:])]): print(vat,info(p))
for n in ('Meyer Sound Lab','Juan Guerrero','Jorge Benítez','MET PRODUCTIONS','Tolo','Altxatune'):
    for p in R.search([('name','ilike',n)]): print(n,info(p))
print(info(R.browse(23394)))
