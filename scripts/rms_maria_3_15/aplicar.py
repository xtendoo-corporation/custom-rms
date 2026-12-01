"""RMS · tareas de María #3 (analítica obligatoria) y #15 (gastos de comerciales sin visa). IDEMPOTENTE.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK; solo aplicar con OK de Dani):
    APPLY=1 odoo shell -d <bd> --no-http < aplicar.py
    odoo shell -d <bd> --no-http < aplicar.py

#3  Analítica obligatoria en facturas de proveedor para cuentas de gasto 61x-69x.
    Se EXCLUYEN 60x (compras de mercaderías: la analítica es solo para gastos, no para lo que se vende)
    y 7xx (ventas: la analítica es solo en compras). Asientos manuales (general) siguen opcionales.
#15 Productos de gasto de empleado (hr.expense): cuenta e IVA por defecto en vez de 600 «Compras» y 21 % B.
    Hotel 629000003 + 10% S (documentado); Avión/Tren/Comidas -> 629000001/2/4 + 10% S (PROPUESTA, a confirmar);
    resto -> 629000030 «Gastos varios» + 21% S (PROPUESTA). Compañías 1, 2 y 3 (RMS, ETA, RJB).
"""
import os

APPLY = bool(os.environ.get('APPLY'))
COMPANY_IDS = (1, 2, 3)
ANALYTIC_PREFIXES = '61,62,63,64,65,66,67,68,69'
DEFAULT = ('629000030', '21% S')
MAPPING = {  # nombre (es/en) -> (cuenta, impuesto)
    'Hotel': ('629000003', '10% S'),
    'Avión': ('629000001', '10% S'),
    'Tren': ('629000002', '10% S'),
    'Comida': ('629000004', '10% S'),
    'Comidas': ('629000004', '10% S'),
    'Meals': ('629000004', '10% S'),
}
out = []


def log(msg):
    out.append(msg)
    print(msg)


# ---- #3 ---------------------------------------------------------------
app = env['account.analytic.applicability'].search([('business_domain', '=', 'bill')])
for rec in app:
    vals = {'applicability': 'mandatory', 'account_prefix': ANALYTIC_PREFIXES}
    if all(rec[k] == v for k, v in vals.items()):
        log('#3 plan %s bill: ya obligatorio (%s)' % (rec.analytic_plan_id.display_name, rec.account_prefix))
    else:
        log('#3 plan %s bill: %s %r -> mandatory %r' % (rec.analytic_plan_id.display_name, rec.applicability, rec.account_prefix, ANALYTIC_PREFIXES))
        rec.write(vals)
if not app:
    log('#3 OMITIDO: no hay aplicabilidad bill')

# ---- #15 --------------------------------------------------------------
for cid in COMPANY_IDS:
    company = env['res.company'].browse(cid)
    if not company.exists():
        continue
    A = env['account.account'].with_company(company)
    T = env['account.tax'].with_context(lang='es_ES')
    Tpl = env['product.template'].with_company(company).with_context(lang='es_ES')

    def acc(code):
        return A.search([('code', '=', code), ('company_ids', 'in', cid)], limit=1)

    def tax(name):
        return T.search([('company_id', '=', cid), ('type_tax_use', '=', 'purchase'), ('name', '=', name)], limit=1)

    dflt = acc(DEFAULT[0])
    if dflt and company.expense_account_id != dflt:
        log('#15 [%s] expense_account_id %s -> %s' % (company.name, company.expense_account_id.code, dflt.code))
        company.expense_account_id = dflt
    for t in Tpl.search([('can_be_expensed', '=', True)]):
        names = {t.with_context(lang=l).name for l in ('es_ES', 'en_US')}
        code, tname = next((v for k, v in MAPPING.items() if k in names), DEFAULT)
        a, tx = acc(code), tax(tname)
        if not (a and tx):
            log('#15 [%s] %s: OMITIDO (cuenta %s: %s, impuesto %s: %s)' % (company.name, t.name, code, bool(a), tname, bool(tx)))
            continue
        cur_tax = t.supplier_taxes_id.filtered(lambda x: x.company_id.id == cid)
        if t.property_account_expense_id == a and cur_tax == tx:
            continue
        log('#15 [%s] %s: %s %s -> %s %s' % (company.name, t.name, t.property_account_expense_id.code or '-',
                                           ','.join(cur_tax.mapped('name')) or '-', code, tname))
        t.property_account_expense_id = a
        t.supplier_taxes_id = [(3, x.id) for x in cur_tax] + [(4, tx.id)]

if APPLY:
    env.cr.commit()
    log('APLICADO')
else:
    env.cr.rollback()
    log('SIMULACIÓN (rollback). APPLY=1 para aplicar')
