I=env['mis.report.instance'].with_context(active_test=False)
print([ (i.id,i.name,i.active) for i in I.search([('name','like','Balance')])][:5], env.lang, env.user.lang)
