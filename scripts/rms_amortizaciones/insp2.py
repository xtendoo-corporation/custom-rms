import json
env.cr.execute("SET TRANSACTION READ ONLY")
env.cr.execute("""select a.id, count(l.id), coalesce(sum(l.balance),0) from account_account a left join account_move_line l on l.account_id=a.id and l.parent_state='posted'
 where a.id in (3530,3535,6158,3534) group by a.id""")
print('@@JSON@@' + json.dumps(env.cr.fetchall(), default=str) + '@@END@@')
env.cr.execute("""select count(*) from account_move_line l join account_account a on a.id=l.account_id where a.id=3535 or a.id=3530""")
env.cr.rollback()
