env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
def code(aid):
    if not aid: return None
    a=env['account.account'].browse(int(aid)); return a.with_company(a.company_ids[:1]).code
for pid in (47994,47982,47993,46497,46498,46496,47986,47987,47988,35683,35687,35686,35685,35684,35686):
    p=env['product.product'].with_context(active_test=False).search([('product_tmpl_id','=',pid)])
    n=env['account.move.line'].search_count([('product_id','in',p.ids),('parent_state','!=','cancel')])
    nd=env['account.move.line'].search_count([('product_id','in',p.ids),('parent_state','=','posted')])
    print('hist',pid,p.mapped('display_name'),'lineas',n,'posted',nd,'landed',env['stock.landed.cost.lines'].search_count([('product_id','in',p.ids)]) if 'stock.landed.cost.lines' in env else '-')
for c in (1,):
    cr.execute("""select m.id,m.name,m.state,m.move_type,m.ref,l.debit-l.credit,l.name,m.create_uid,m.invoice_date from account_move_line l join account_account a on a.id=l.account_id join account_move m on m.id=l.move_id where l.company_id=1 and a.code_store->>'1'='624000000'""")
    print('624',cr.fetchall())
print('--- diarios')
J=env['account.journal'].with_context(active_test=False)
for j in J.search([('company_id','in',(1,2,3)),('type','in',('sale','purchase'))],order='company_id,code'):
    jj=j.with_company(j.company_id)
    print('J',j.company_id.id,j.id,j.code,j.name,j.type,'act' if j.active else 'ARCH','cta',jj.default_account_id.code,'apuntes',env['account.move.line'].search_count([('journal_id','=',j.id)]),[f for f in j._fields if 'sii' in f][:4])
print('--- DUAIM',J.search([('code','=','DUAIM')]).mapped(lambda j:(j.id,j.company_id.id,j.name,j.active)))
print('--- partners CSV')
import csv
rows=[r for r in csv.DictReader(open('/tmp/__nonexistent__'))] if False else []
