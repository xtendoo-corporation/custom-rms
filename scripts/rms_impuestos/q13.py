print([ (f,v.type) for f,v in env['account.asset.line']._fields.items() if f not in ('create_uid','write_uid','create_date','write_date','display_name','id')])
print(env['account.asset.profile']._fields['method'].get_description(env)['selection'])
