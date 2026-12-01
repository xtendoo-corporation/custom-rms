"""RMS · tareas de María #3 (analítica obligatoria) y #15 (gastos de comerciales sin visa). IDEMPOTENTE.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK; solo aplicar con OK de Dani):
    APPLY=1 odoo shell -d <bd> --no-http < aplicar.py
    odoo shell -d <bd> --no-http < aplicar.py

#3  Analítica obligatoria (decisión de Dani; Jorge lo pidió) en TODAS las cuentas de gasto e ingreso (prefijos 6 y 7),
    en factura de proveedor y de cliente. Asientos manuales (general) siguen opcionales.
#4  Archiva las analíticas creadas automáticamente desde proyectos que no se usan (no se ofrecen al imputar);
    conserva Interno/Internal/Calendario fiscal-contable y toda cuenta con líneas o apuntes.
#5  Analíticas comunes a las sociedades: company_id vacío (si alguna sin apuntes tuviera compañía, se deja vacía).
#15 Productos de gasto de empleado (hr.expense): cuenta e IVA por defecto en vez de 600 «Compras» y 21 % B.
    Hotel 629000003 + 10% S; Avión/Tren/Comidas -> 629000001/2/4 + 10% S (decisión de Dani);
    resto -> 629000030 «Gastos varios» + 21% S (sin dato de cuenta concreta: se queda ahí). Compañías 1, 2 y 3 (RMS, ETA, RJB).
"""
import os

APPLY = bool(os.environ.get('APPLY'))
COMPANY_IDS = (1, 2, 3)
ANALYTIC_PREFIXES = '6,7'
KEEP_PROJECTS = ('Interno', 'Internal', 'Calendario fiscal-contable')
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
# Decisión de Dani (Jorge lo pidió): obligatoria en TODAS las cuentas de gasto e ingreso (grupos 6 y 7).
# Se aplica a factura de proveedor (bill) y factura de cliente (invoice, estaba «unavailable»).
# Los asientos manuales (general) siguen opcionales en 6,7 (pregunta abierta en el plan).
for domain in ('bill', 'invoice'):
    for rec in env['account.analytic.applicability'].search([('business_domain', '=', domain)]):
        vals = {'applicability': 'mandatory', 'account_prefix': ANALYTIC_PREFIXES}
        if all(rec[k] == v for k, v in vals.items()):
            log('#3 plan %s %s: ya obligatorio (%s)' % (rec.analytic_plan_id.display_name, domain, rec.account_prefix))
        else:
            log('#3 plan %s %s: %s %r -> mandatory %r' % (rec.analytic_plan_id.display_name, domain, rec.applicability, rec.account_prefix, ANALYTIC_PREFIXES))
            rec.write(vals)

# ---- #4 analíticas creadas automáticamente desde proyectos ------------------
# Solo valen las creadas a conciencia (Sage ids 28-42 y FORM-*). Las que Odoo creó al crear cada proyecto
# (project_project.account_id) y NO se usan se ARCHIVAN para que el selector de imputación no las ofrezca.
# Se conservan (no se archivan): proyectos de uso real/interno (KEEP_PROJECTS) y cualquier cuenta con apuntes
# (account.analytic.line o distribución analítica en apuntes). Archivar una cuenta de proyecto con hoja de horas
# bloquea imputar horas (Odoo muestra aviso en el proyecto), por eso solo se archivan las sin ninguna línea.
Account = env['account.analytic.account'].with_context(active_test=False)
Project = env['project.project'].with_context(active_test=False)
for proj in Project.search([('account_id', '!=', False)], order='account_id'):
    acc = proj.account_id
    if not acc.active:
        continue
    if proj.name in KEEP_PROJECTS:
        log('#4 conservada %s (%s): proyecto de uso real/interno' % (acc.display_name, proj.company_id.name or 'común'))
        continue
    used_lines = env['account.analytic.line'].search_count([('account_id', '=', acc.id)])
    env.cr.execute("SELECT count(*) FROM account_move_line WHERE analytic_distribution ? %s", (str(acc.id),))
    used_aml = env.cr.fetchone()[0]
    if used_lines or used_aml:
        log('#4 conservada %s: tiene %d líneas analíticas y %d apuntes' % (acc.display_name, used_lines, used_aml))
        continue
    log('#4 archivar %s (proyecto %s #%d)' % (acc.display_name, proj.name, proj.id))
    acc.active = False

# ---- #5 analíticas comunes a las sociedades (company_id vacío) --------------
for acc in Account.search([('company_id', '!=', False), ('project_ids', '=', False)]):
    env.cr.execute("SELECT count(*) FROM account_move_line WHERE analytic_distribution ? %s", (str(acc.id),))
    used = env['account.analytic.line'].search_count([('account_id', '=', acc.id)]) + env.cr.fetchone()[0]
    if used:
        log('#5 %s mantiene compañía %s (tiene %d apuntes)' % (acc.display_name, acc.company_id.name, used))
    else:
        log('#5 %s: compañía %s -> común' % (acc.display_name, acc.company_id.name))
        acc.company_id = False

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
