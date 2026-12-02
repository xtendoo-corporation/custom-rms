"""RMS · REVIERTE aplicar.py a partir del snapshot (INPUT_B64 = snapshot json; CREATED_B64 = lista de creados).
    run.py local|prod revertir.py APPLY=1 --input ~/backups/rms/<snap>.json     (sin APPLY: simulación con rollback)
Restaura ir.default, campos de res.company, propiedades de productos (jsonb), activo/landed_cost_ok, cuentas a pagar de
terceros, cuenta por defecto y estado de los diarios; y borra (o archiva si tienen uso) los registros creados."""
import base64
import json
import os

APPLY = bool(os.environ.get('APPLY'))
snap = json.loads(base64.b64decode(os.environ['INPUT_B64']).decode())
CR = env.cr
n = [0]
created = json.loads(base64.b64decode(os.environ['CREATED_B64']).decode()) if os.environ.get('CREATED_B64') else []


def j(v):
    return None if v is None else json.dumps(v)


Def = env['ir.default']
for r in snap['ir_default']:
    fname = r['field']
    Def.set('product.category', fname, json.loads(r['json_value']), company_id=r['company_id'])
    n[0] += 1
for r in snap['res_company']:
    CR.execute("UPDATE res_company SET expense_account_id=%s,income_account_id=%s,account_stock_valuation_id=%s WHERE id=%s",
               (r['expense_account_id'], r['income_account_id'], r['account_stock_valuation_id'], r['id']))
    n[0] += 1
for r in snap['product_template']:
    CR.execute("""UPDATE product_template SET active=%s,property_account_expense_id=%s::jsonb,property_account_income_id=%s::jsonb,
                  landed_cost_ok=%s WHERE id=%s""",
               (r['active'], j(r['expense']), j(r['income']), r['landed_cost_ok'], r['id']))
    n[0] += 1
for r in snap['res_partner']:
    CR.execute("UPDATE res_partner SET property_account_payable_id=%s::jsonb,active=%s WHERE id=%s",
               (j(r['payable']), r['active'], r['id']))
    n[0] += 1
for r in snap['account_journal']:
    CR.execute("UPDATE account_journal SET default_account_id=%s,active=%s WHERE id=%s", (r['default_account_id'], r['active'], r['id']))
    n[0] += 1
env.invalidate_all()
# registros creados: se borran si no tienen uso; si lo tienen se archivan
for model, rid in reversed(created):
    rec = env[model].with_context(active_test=False).browse(rid).exists()
    if not rec:
        continue
    try:
        with env.cr.savepoint():
            rec.unlink()
        print('borrado %s %s' % (model, rid))
    except Exception as e:  # noqa
        if 'active' in rec._fields:
            rec.active = False
        print('archivado (tiene uso) %s %s: %s' % (model, rid, str(e).splitlines()[0][:80]))
env.registry.clear_cache()
print('FILAS RESTAURADAS: %d' % n[0])
if APPLY:
    env.cr.commit()
    print('REVERTIDO')
else:
    env.cr.rollback()
    print('SIMULACIÓN (rollback)')
