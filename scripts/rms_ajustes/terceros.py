"""RMS · ajuste terceros (Dani, 2-dic): Juan Guerrero Márquez (22805) y Digi-Key (27894) vuelven a su cuenta a pagar
ANTERIOR (la del snapshot pre-correccion-cuentas). IDEMPOTENTE. APPLY=1 confirma; sin él, rollback.
Entrada: INPUT_B64 = snapshot ~/backups/rms/*pre-correccion-cuentas*.json (res_partner[].payable = {cia: account_id} | None).
Si el anterior es None (heredaba el defecto de la compañía) se elimina la propiedad propia."""
import base64, json, os
APPLY = bool(os.environ.get('APPLY'))
CIAS = (1, 2, 3)
IDS = (22805, 27894)
CR = env.cr
snap = json.loads(base64.b64decode(os.environ['INPUT_B64']))
prev = {r['id']: r['payable'] for r in snap['res_partner'] if r['id'] in IDS}
assert set(prev) == set(IDS), prev
ch = [0]
if os.environ.get('SNAPSHOT'):
    CR.execute("SELECT id,name,property_account_payable_id FROM res_partner WHERE id IN %s ORDER BY id", (IDS + (23878,),))
    print('@@SNAP@@' + json.dumps({'res_partner': [dict(id=r[0], name=r[1], payable=r[2]) for r in CR.fetchall()]}) + '@@ENDSNAP@@')
for pid in IDS:
    p = env['res.partner'].with_context(active_test=False).browse(pid)
    for cid in CIAS:
        CR.execute("SELECT property_account_payable_id->>%s FROM res_partner WHERE id=%s", (str(cid), pid))
        own = CR.fetchone()[0]
        want = (prev[pid] or {}).get(str(cid))
        if (own and int(own)) == (want and int(want)) or (own is None and want is None):
            continue
        a = env['account.account'].browse(int(want)) if want else None
        print('  · [cía %s] %s (%s): a pagar %s -> %s' % (cid, p.name, pid, own, want))
        ch[0] += 1
        p.with_company(cid).property_account_payable_id = a or False
env.flush_all()
# informe de lectura
for pid in IDS + (23878,):
    p = env['res.partner'].with_context(active_test=False).browse(pid)
    print('  %s (%s): propia=%s efectiva=%s' % (p.name, pid, {c: p.with_company(c).property_account_payable_id.code for c in CIAS}, {c: (p.with_company(c).property_account_payable_id or p.with_company(c).company_id.partner_id.property_account_payable_id).code or env['res.company'].browse(c).partner_id.with_company(c).property_account_payable_id.code for c in CIAS}))
print('CAMBIOS: %d' % ch[0])
if APPLY:
    env.cr.commit(); print('APLICADO')
else:
    env.cr.rollback(); print('SIMULACIÓN (rollback)')
