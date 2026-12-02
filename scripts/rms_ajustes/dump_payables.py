import hashlib, json
env.cr.execute("SELECT id, property_account_payable_id FROM res_partner WHERE property_account_payable_id IS NOT NULL ORDER BY id")
rows = env.cr.fetchall()
print('PAYABLES n=%d sha=%s' % (len(rows), hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()[:16]))
print('@@SNAP@@' + json.dumps({r[0]: r[1] for r in rows}) + '@@ENDSNAP@@')
