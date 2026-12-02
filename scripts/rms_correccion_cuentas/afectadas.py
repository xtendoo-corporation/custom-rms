env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
cr.execute("""select m.id,m.name,m.state,m.move_type,m.company_id,j.code,m.date,p.name,m.ref,
  string_agg(distinct a.code_store->>m.company_id::text,',') ,round(sum(l.balance) filter (where a.code_store->>m.company_id::text in ('629000030','700000000','310000000','624000000','631000000','623300000','628300000')),2)
 from account_move_line l join account_move m on m.id=l.move_id join account_account a on a.id=l.account_id join account_journal j on j.id=m.journal_id left join res_partner p on p.id=m.partner_id
 where m.company_id in (1,2,3) and (a.code_store->>m.company_id::text in ('629000030','700000000','310000000','624000000','631000000','623300000','628300000')
   or m.partner_id in (22805,23394,27894,22595,22671,22008,22467,26775,18528))
   and m.state<>'cancel' and j.code not in ('APE')
 group by 1,2,3,4,5,6,7,8,9 order by m.company_id,m.id""")
for r in cr.fetchall(): print(r)
cr.execute("""select m.id,m.name,m.state,j.code,a.code_store->>'1',round(l.balance,2),l.name from account_move_line l join account_move m on m.id=l.move_id join account_account a on a.id=l.account_id join account_journal j on j.id=m.journal_id where j.code='APE' and a.code_store->>m.company_id::text in ('629000030','700000000','310000000') and m.company_id=1""")
print('APE:',cr.fetchall())
cr.execute("select id,name,state,move_type,ref from account_move where id in (select move_id from account_move_line where product_id in (select id from product_product where product_tmpl_id in (47982,46497,46496)))")
print('moves con productos tocados:',cr.fetchall())
