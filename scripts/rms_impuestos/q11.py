for m in ('commission','commission.item','res.partner','commission.settlement','commission.make.settle','commission.mixin','sale.order.line.agent' ,'account.invoice.line.agent','commission.settlement.line'):
    if m in env:
        M=env[m]; print(m, [ (f, v.type) for f,v in M._fields.items() if any(k in f for k in ('agent','commission','settle','amount','section','fix','rate','payment','date','invoice'))][:40] if m!='res.partner' else [f for f in M._fields if 'agent' in f or 'commission' in f or 'settle' in f])
print([m for m in env if 'agent' in m or 'commission' in m])
