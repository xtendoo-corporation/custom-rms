env.cr.execute("SET TRANSACTION READ ONLY")
cr=env.cr
ids=set(env['hr.employee'].sudo().search([('active','=',True)]).mapped('work_contact_id').ids)|{23394,22805,1,27546,23878,22595,26796,22671,22008,27894,22467,26775,18528,27186}
cr.execute("""select l.partner_id,p.name,a.code_store->>'1',count(*),round(sum(l.balance)::numeric,2),count(*) filter (where not l.reconciled) from account_move_line l join account_account a on a.id=l.account_id join res_partner p on p.id=l.partner_id where l.partner_id in %s and a.account_type='liability_payable' and l.parent_state in ('posted','draft') group by 1,2,3""",(tuple(ids),))
print('partner,nombre,cuenta,apuntes,saldo,sin_conciliar'); [print(r) for r in cr.fetchall()]
cr.execute("""select count(*) from hr_expense e where e.state not in ('draft','refused') and e.employee_id in (select id from hr_employee where active)""")
print('gastos de empleados no borrador:',cr.fetchall())
cr.execute("select count(*),count(*) filter (where state='draft') from hr_expense"); print('hr_expense total/borrador',cr.fetchall())
