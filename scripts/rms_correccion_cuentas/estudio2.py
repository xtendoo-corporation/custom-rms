env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
def code(aid):
    if not aid: return None
    a=env['account.account'].browse(int(aid)); return a.with_company(a.company_ids[:1]).code
J=env['account.journal'].with_context(active_test=False)
for j in J.search([('company_id','in',(1,2,3)),('type','in',('sale','purchase','general'))],order='company_id,code'):
    n=env['account.move.line'].search_count([('journal_id','=',j.id)])
    print('J',j.company_id.id,j.id,j.code,j.name,j.type,'act' if j.active else 'ARCH','cta',j.default_account_id.code,'apuntes',n,'sii',getattr(j,'l10n_es_sii_enabled',None) if hasattr(j,'l10n_es_sii_enabled') else '?')
for j in J.search([('company_id','=',1),('type','=','bank'),('code','=','BNK1')]):
    print('BNK1',j.id,j.active,env['account.move.line'].search_count([('journal_id','=',j.id)]),env['account.move'].search_count([('journal_id','=',j.id)]))
P=env['product.template'].with_context(active_test=False)
for p in P.search(['|','|',('name','ilike','plástico'),('name','ilike','plastico'),('default_code','ilike','DUA')]):
    print('PROD',p.id,p.default_code,p.name,p.active,p.type,p.categ_id.complete_name, 'taxes',p.supplier_taxes_id.mapped('name'), [ (c.id,code(p.with_company(c).property_account_expense_id.id)) for c in env['res.company'].browse([1,2,3])])
for p in P.search(['|','|','|',('name','ilike','transp'),('default_code','ilike','TRP'),('name','ilike','Hotel'),('name','ilike','aranc')]):
    print('PROD2',p.id,p.default_code,p.name,p.active,p.categ_id.complete_name,[code(p.with_company(c).property_account_expense_id.id) for c in env['res.company'].browse([1,2,3])])
print('productos de gasto (can_be_expensed):')
for p in P.search([('can_be_expensed','=',True)]):
    print('EXP',p.id,p.default_code,p.name,p.active,p.categ_id.complete_name,[code(p.with_company(c).property_account_expense_id.id) for c in env['res.company'].browse([1,2,3])], p.standard_price)
# Movimientos con 624/transp compras
for c in (1,2,3):
    cr.execute("""select count(*),sum(debit-credit) from account_move_line l join account_account a on a.id=l.account_id where l.company_id=%s and a.code_store->>%s='624000000' and l.parent_state<>'cancel'""",(c,str(c)))
    print('apuntes 624 cía',c,cr.fetchall())
