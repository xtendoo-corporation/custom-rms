# SOLO LECTURA: estado actual de defectos, cuentas, categorías y productos
import json
env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
def code(aid):
    if not aid: return None
    a=env['account.account'].browse(int(aid)); return a.with_company(a.company_ids[:1]).code
AA=env['account.account'].with_context(active_test=False)
CODES=['600000100','600000200','600000300','600000777','600000999','600001000','700001000','300000000','629000030','700000000','310000000','752000000','400000000','410000000','465000000','629000011','628000100','600000000']
for cid in (1,2,3):
    c=env['res.company'].browse(cid)
    print('== cía',cid,c.name)
    for cd in CODES:
        a=AA.with_company(c).search([('code','=',cd),('company_ids','in',cid)])
        print('  ',cd,[(x.id,x.name,x.account_type,x.active) for x in a])
    cr.execute("select f.name,d.json_value from ir_default d join ir_model_fields f on f.id=d.field_id where d.field_id in (4998,4999,8887) and d.company_id=%s",(cid,))
    print('  defaults',[(n,v,code(v)) for n,v in cr.fetchall()])
# categorías con valor propio
for col in ('property_account_expense_categ_id','property_account_income_categ_id','property_stock_valuation_account_id'):
    cr.execute("select count(*) from product_category where %s is not null"%col)
    print(col,'categorías con valor propio:',cr.fetchone())
cr.execute("select count(*) from product_category"); print('total cat',cr.fetchone())
for col in ('property_account_expense_id','property_account_income_id'):
    cr.execute("select count(*) from product_template where %s is not null"%col); print(col,'productos con valor propio',cr.fetchone())
cr.execute("select count(*),count(*) filter (where active) from product_template"); print('templates',cr.fetchone())
# detalle productos con cuenta propia (jsonb por compañía)
cr.execute("select id,name->>'es_ES',name->>'en_US',active,property_account_expense_id,property_account_income_id,categ_id from product_template where property_account_expense_id is not null or property_account_income_id is not null order by id")
for r in cr.fetchall():
    ex=r[4] or {}; inc=r[5] or {}
    print(r[0],r[1] or r[2],'act' if r[3] else 'ARCH','| gasto',{k:code(v) for k,v in ex.items()},'| ingreso',{k:code(v) for k,v in inc.items()})
