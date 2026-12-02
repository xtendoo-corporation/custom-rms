"""RMS · cuentas de gastos de comerciales confirmadas por Jorge (correo 1-dic). IDEMPOTENTE.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK):
    APPLY=1 odoo shell -d <bd> --no-http < aplicar.py
    odoo shell -d <bd> --no-http < aplicar.py
    SNAPSHOT=/ruta/fichero.json  -> vuelca antes de tocar el estado de cuentas y productos afectados.

- Taxi / Uber / Cabify y Parking -> 629000006 «Otros Gastos de Desplazamiento».
- Gasolina/Electricidad (combustibles) -> 629000034 «Gastos de repostaje combustibles» (cuenta NUEVA,
  se crea clonando tipo/grupo/etiquetas/conciliable de 629000006 en cada compañía).
El IVA (21 % S) de los productos no se toca. Compañías 1, 2 y 3 (RMS, ETA, RJB).
Si 629000034 ya existe con otro nombre o tipo, o falta 629000006 -> aborta sin cambios.
"""
import json
import os

APPLY = bool(os.environ.get('APPLY'))
SNAPSHOT = os.environ.get('SNAPSHOT')
COMPANY_IDS = (1, 2, 3)
BASE_CODE, NEW_CODE, NEW_NAME = '629000006', '629000034', 'Gastos de repostaje combustibles'
MAPPING = {'Taxi / Uber / Cabify': BASE_CODE, 'Parking': BASE_CODE, 'Gasolina/Electricidad': NEW_CODE}
out, changes = [], 0


def log(msg):
    out.append(msg)
    print(msg)


Tpl = env['product.template'].with_context(active_test=False, lang='es_ES')
prods = Tpl.search([('name', 'in', list(MAPPING)), ('can_be_expensed', '=', True)])
assert {p.name for p in prods} == set(MAPPING) and len(prods) == len(MAPPING), prods.mapped('name')


def acc(company, code):
    return env['account.account'].with_company(company).with_context(active_test=False).search(
        [('code', '=', code), ('company_ids', 'in', company.id)])


def snap():
    res = {'accounts': [], 'products': []}
    for cid in COMPANY_IDS:
        c = env['res.company'].browse(cid)
        for code in (BASE_CODE, NEW_CODE):
            for a in acc(c, code):
                res['accounts'].append({'company': cid, 'id': a.id, 'code': a.code, 'name': a.name,
                                        'type': a.account_type, 'active': a.active})
        for p in prods.with_company(c):
            res['products'].append({'company': cid, 'id': p.id, 'name': p.name,
                                    'expense_account': p.property_account_expense_id.code or None,
                                    'expense_account_id': p.property_account_expense_id.id or None})
    return res


before = snap()
if SNAPSHOT:
    with open(SNAPSHOT, 'w') as f:
        json.dump(before, f, ensure_ascii=False, indent=1, default=str)
    log('snapshot -> %s' % SNAPSHOT)

for cid in COMPANY_IDS:
    c = env['res.company'].browse(cid)
    assert c.exists(), cid
    base = acc(c, BASE_CODE)
    assert len(base) == 1, 'cía %s: %s no existe o está duplicada' % (cid, BASE_CODE)
    new = acc(c, NEW_CODE)
    if new:
        assert len(new) == 1 and new.account_type == base.account_type, 'cía %s: %s ya existe distinta' % (cid, NEW_CODE)
        assert new.name == NEW_NAME, 'cía %s: %s ya existe con nombre %r' % (cid, NEW_CODE, new.name)
        if not new.active:
            raise AssertionError('cía %s: %s existe archivada' % (cid, NEW_CODE))
    else:
        new = env['account.account'].with_company(c).create({
            'code': NEW_CODE, 'name': NEW_NAME, 'account_type': base.account_type,
            'company_ids': [(6, 0, [cid])], 'reconcile': base.reconcile, 'non_trade': base.non_trade,
            'tag_ids': [(6, 0, base.tag_ids.ids)], 'currency_id': base.currency_id.id or False,
            'tax_ids': [(6, 0, base.tax_ids.ids)],
        })
        changes += 1
        log('[%s] cuenta %s creada (id %s) desde %s' % (c.name, NEW_CODE, new.id, BASE_CODE))
    for p in prods.with_company(c):
        target = new if MAPPING[p.name] == NEW_CODE else base
        if p.property_account_expense_id == target:
            continue
        log('[%s] %s: %s -> %s' % (c.name, p.name, p.property_account_expense_id.code or '-', target.code))
        p.property_account_expense_id = target
        changes += 1

env.flush_all()
log('CAMBIOS: %d' % changes)
if APPLY:
    env.cr.commit()
    log('APLICADO')
else:
    env.cr.rollback()
    log('SIMULACIÓN (rollback). APPLY=1 para aplicar')
print('@@AFTER@@' + json.dumps(snap() if APPLY else before, default=str))
