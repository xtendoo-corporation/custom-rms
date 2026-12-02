"""RMS · corrección de cuentas contables (Jorge, 2-dic-2026 + decisiones de Dani). IDEMPOTENTE.

Uso (odoo shell; por defecto SIMULACIÓN con ROLLBACK):
    run.py local|prod aplicar.py APPLY=1 SNAPSHOT=1 --snap ~/backups/rms/snap.json
Sin APPLY no se confirma nada (rollback). SNAPSHOT vuelca el estado previo (SQL crudo, jsonb) de todo lo que se
puede tocar y, junto a él, snap.json.created.json con los registros creados (para revertir; ver revertir.py).

Qué hace (compañías 1-3 RMS, ET, RJB; las demás no se tocan):
 1. Cuentas: asegura 600000100/200/300/777/999, 600001000, 700001000, 300000000 (las crea si faltan).
 2. Defectos de compañía (ir.default de product.category y campos res.company.expense/income/stock) -> 600001000/700001000/300000000.
    Las categorías no tienen valor propio, así que las 291 categorías y los productos sin cuenta propia heredan.
 3. Productos con cuenta propia: transportes de compras -> 600000200, plástico -> 600000300 (un solo producto,
    se archiva DUA-PLAS), aranceles -> 600000100, gastos de empleados por su cuenta de Sage, productos nuevos
    «Material informático» y «Suministro eléctrico». Las cuentas propias de los productos se replican en ET y RJB.
 4. Diarios: F -> 752000000, FACTU -> 600001000, A/D/E (e INV archivado) -> 700001000; BNK1 se archiva solo si no
    tiene apuntes; DUAIM («IVA importación (DUA, sin SII)») en RMS si no existe.
 5. Terceros: proveedores 410->400 / 400->410 según el CSV, Meyer Sound Lab Inc. -> 400, Juan Guerrero -> 410.
 6. Empleados: contacto de trabajo de cada empleado activo -> 465 (deuda de gastos de empleados).
No toca facturas, asientos ni cuentas en ROJO de Jorge. Si una cuenta necesaria no existe o un dato no cuadra: aborta.
"""
import csv
import json
import os

APPLY = bool(os.environ.get('APPLY'))
SNAPSHOT = os.environ.get('SNAPSHOT')
CIAS = (1, 2, 3)
out, changes, created = [], [0], []
CR = env.cr
AA = env['account.account'].with_context(active_test=False)
TPL = env['product.template'].with_context(active_test=False, lang='es_ES')
PART = env['res.partner'].with_context(active_test=False)


def log(msg):
    out.append(msg)
    print(msg)


def chg(msg):
    changes[0] += 1
    log('  · ' + msg)


def company(cid):
    return env['res.company'].browse(cid)


def acc(cid, code, must=True):
    a = AA.with_company(cid).search([('code', '=', code), ('company_ids', 'in', cid)])
    a = a.filtered('active') or a
    if len(a) > 1:
        raise AssertionError('cía %s: cuenta %s duplicada %s' % (cid, code, a.ids))
    if must and not a:
        raise AssertionError('cía %s: falta la cuenta %s' % (cid, code))
    return a


# --------------------------------------------------------------------------------------------------
# Definición de lo que se pide
# --------------------------------------------------------------------------------------------------
ENSURE = [  # (código, nombre, tipo, cuenta plantilla para clonar etiquetas/atributos)
    ('600000100', 'Aranceles Aduaneros', 'expense', '600000000'),
    ('600000200', 'Transportes de Compras', 'expense', '600000000'),
    ('600000300', 'Impuesto al plástico', 'expense', '600000000'),
    ('600000777', 'FACTURACION CRUZADA ENTRE EMPRE DEL GRUP', 'expense', '600000000'),
    ('600000999', 'Diferencias de Cambio Divisas', 'expense', '600000000'),
    ('600001000', 'COMPRAS', 'expense', '600000000'),
    ('700001000', 'VENTAS', 'income', '700000000'),
    ('300000000', 'Merchandise A', 'asset_current', '310000000'),
]
DEF_EXPENSE, DEF_INCOME, DEF_STOCK = '600001000', '700001000', '300000000'
DEFAULTS = (('property_account_expense_categ_id', DEF_EXPENSE), ('property_account_income_categ_id', DEF_INCOME),
            ('property_stock_valuation_account_id', DEF_STOCK))
COMODINES = ('629000030', '700000000', '310000000')

# producto -> cuenta de gasto. Clave ('code', default_code) o ('name', nombre es_ES)
PRODUCT_TARGET = [
    (('code', 'GTO-TRP'), '600000200'),                                   # transporte de compras (Dani, sustituye al 624)
    (('code', 'GTO-TRP-NS'), '600000200'),
    (('name', 'FORM – Transporte internacional'), '600000200'),
    (('name', 'Impuesto al plástico'), '600000300'),                      # el producto que se queda (landed cost)
    (('code', 'DUA-PLAS'), '600000300'),                                  # duplicado: alineado y archivado
    (('name', 'Aranceles aduaneros'), '600000100'),
    (('name', 'FORM – Aranceles'), '600000100'),
    (('name', 'Material Limpieza'), '629000015'),
    (('name', 'Material Ferretería'), '629000013'),
    (('name', 'Material Oficina'), '629000100'),
    (('name', 'Gastos embalaje'), '629000024'),
    (('name', 'Gastos Propaganda y Publicidad'), '627000000'),
    (('code', 'GIFT'), '627100000'),                                      # Regalos
    (('code', 'GTO-HOTEL'), '629000003'),
    (('code', 'TRANS & ACC'), '629000003'),                               # Viaje y alojamiento (3 gastos reales: no se archiva)
    (('code', 'MIL'), '629000006'),                                       # Kilometraje
    (('code', 'COMM'), '629000005'),                                      # Comunicación
    (('name', 'FORM – Suministro telefonía'), '629000005'),
    (('code', 'EXP_GEN'), '629000000'),                                   # «Gastos» genérico -> Otros servicios
]
ARCHIVE_PRODUCTS = [('code', 'DUA-PLAS')]
NEW_PRODUCTS = [  # (código, nombre, cuenta)
    ('GTO-INFO', 'Gasto - Material informático (IVA 21%)', '629000011'),
    ('GTO-ELEC', 'Gasto - Suministro eléctrico (IVA 21%)', '628000100'),
]
CLONE_FROM = ('code', 'GTO-OTROS')
JOURNAL_DEFAULT = {'F': '752000000', 'FACTU': DEF_EXPENSE, 'A': DEF_INCOME, 'D': DEF_INCOME, 'E': DEF_INCOME,
                   'INV': DEF_INCOME}
EMPLOYEE_PAYABLE = '465000000'


def find_tmpl(spec, must=True):
    kind, val = spec
    dom = [('default_code', '=', val)] if kind == 'code' else [('name', '=', val)]
    r = TPL.search(dom)
    if len(r) > 1 and kind == 'name':
        r = r.filtered(lambda p: p.type == 'service') or r
    if must and len(r) != 1:
        raise AssertionError('producto %s no único/no existe: %s' % (spec, r.ids))
    return r


def prod_acc(p, cid, kind='expense'):
    return getattr(p.with_company(cid), 'property_account_%s_id' % kind)


# --------------------------------------------------------------------------------------------------
# Plan previo (lectura) para el snapshot: quién puede cambiar
# --------------------------------------------------------------------------------------------------
def partner_plan():
    """-> {partner_id: (cuenta destino, motivo)}"""
    plan = {}
    # empleados activos: 465 (prioridad)
    emp_partners = set()
    for e in env['hr.employee'].sudo().search([('active', '=', True)]):
        wc = e.work_contact_id
        if not wc or wc.supplier_rank > 0 or (wc.company_id and wc.company_id.id not in CIAS):
            continue
        emp_partners.add(wc.id)
        plan[wc.id] = (EMPLOYEE_PAYABLE, 'empleado %s' % e.name)
    # CSV
    import base64
    import io
    rows = list(csv.DictReader(io.StringIO(base64.b64decode(os.environ['CSV_B64']).decode('utf-8'))))
    for r in rows:
        tgt = {'DEBERIA_400': '400000000', 'DEBERIA_410': '410000000', 'MIXTO_REVISAR': '400000000'}[r['veredicto']]
        cand = PART.search([('vat', '=', r['nif']), ('name', '=', r['name'])])
        cand = cand.filtered(lambda p: not p.company_id or p.company_id.id in CIAS)
        if not cand:
            log('  ! CSV sin partner en cías 1-3: %s / %s' % (r['nif'], r['name']))
        for p in cand:
            if p.id in emp_partners:
                log('  ! CSV %s (%s): es contacto de un empleado -> se queda 465' % (p.name, p.id))
            else:
                plan.setdefault(p.id, (tgt, 'CSV %s' % r['veredicto']))
    # Meyer Sound Lab Inc. y Juan Guerrero
    for vat, name, tgt in (('94-2556054', 'MEYER SOUND LAB. INC.', '400000000'),
                           ('77809580M', 'JUAN GUERRERO MARQUEZ', '410000000')):
        p = PART.search([('vat', '=', vat), ('name', '=', name)])
        assert len(p) == 1, (name, p.ids)
        plan[p.id] = (tgt, name)
    return plan


PLAN_PARTNERS = partner_plan()

# --------------------------------------------------------------------------------------------------
# Snapshot previo (SQL crudo)
# --------------------------------------------------------------------------------------------------
def snapshot():
    s = {'ir_default': [], 'product_template': [], 'res_partner': [], 'account_journal': [], 'res_company': []}
    CR.execute("SELECT id,expense_account_id,income_account_id,account_stock_valuation_id FROM res_company WHERE id IN %s", (CIAS,))
    s['res_company'] = [dict(id=r[0], expense_account_id=r[1], income_account_id=r[2], account_stock_valuation_id=r[3]) for r in CR.fetchall()]
    CR.execute("""SELECT d.id,d.field_id,f.name,d.company_id,d.json_value FROM ir_default d JOIN ir_model_fields f ON f.id=d.field_id
                  WHERE f.model='product.category' AND f.name IN %s AND d.company_id IN %s AND d.user_id IS NULL AND d.condition IS NULL""",
               (tuple(n for n, _ in DEFAULTS), CIAS))
    s['ir_default'] = [dict(id=r[0], field_id=r[1], field=r[2], company_id=r[3], json_value=r[4]) for r in CR.fetchall()]
    CR.execute("""SELECT id,active,property_account_expense_id,property_account_income_id,landed_cost_ok,default_code,name->>'es_ES'
                  FROM product_template WHERE property_account_expense_id IS NOT NULL OR property_account_income_id IS NOT NULL
                  OR landed_cost_ok OR default_code IN ('DUA-PLAS','GTO-OTROS') ORDER BY id""")
    s['product_template'] = [dict(id=r[0], active=r[1], expense=r[2], income=r[3], landed_cost_ok=r[4], code=r[5], name=r[6])
                             for r in CR.fetchall()]
    pids = tuple(PART.search([('id', 'child_of', list(PLAN_PARTNERS))]).ids) or (0,)  # los hijos heredan al escribir en el padre
    CR.execute("SELECT id,name,property_account_payable_id,active FROM res_partner WHERE id IN %s", (pids,))
    s['res_partner'] = [dict(id=r[0], name=r[1], payable=r[2], active=r[3]) for r in CR.fetchall()]
    CR.execute("SELECT id,company_id,code,default_account_id,active FROM account_journal WHERE company_id IN %s ORDER BY id", (CIAS,))
    s['account_journal'] = [dict(id=r[0], company_id=r[1], code=r[2], default_account_id=r[3], active=r[4]) for r in CR.fetchall()]
    return s


if SNAPSHOT:
    print('@@SNAP@@' + json.dumps(snapshot(), ensure_ascii=False, default=str) + '@@ENDSNAP@@')
    log('snapshot emitido (lo guarda run.py en %s)' % SNAPSHOT)

# --------------------------------------------------------------------------------------------------
# 1. Cuentas
# --------------------------------------------------------------------------------------------------
log('1. Cuentas necesarias')
for cid in CIAS:
    c = company(cid)
    for code, name, atype, tmpl_code in ENSURE:
        a = acc(cid, code, must=False)
        if a:
            assert a.account_type == atype, 'cía %s: %s es %s (se esperaba %s)' % (cid, code, a.account_type, atype)
            if not a.active:
                raise AssertionError('cía %s: %s está archivada' % (cid, code))
            continue
        tmpl = acc(cid, tmpl_code)
        new = env['account.account'].with_company(c).create({
            'code': code, 'name': name, 'account_type': atype, 'company_ids': [(6, 0, [cid])],
            'reconcile': False, 'tag_ids': [(6, 0, tmpl.tag_ids.ids)],
        })
        created.append(('account.account', new.id))
        chg('[%s] cuenta %s «%s» creada (id %s)' % (c.name, code, name, new.id))
# cuentas de destino de productos/diarios/empleados: deben existir
need = {t for _, t in PRODUCT_TARGET} | {t for _, _, t in NEW_PRODUCTS} | set(JOURNAL_DEFAULT.values()) | \
       {EMPLOYEE_PAYABLE, '400000000', '410000000', '472000000'}
for cid in CIAS:
    for code in sorted(need):
        acc(cid, code)

# --------------------------------------------------------------------------------------------------
# 2. Defectos de compañía
# --------------------------------------------------------------------------------------------------
log('2. Defectos de compañía (categorías de producto)')
Def = env['ir.default']
for cid in CIAS:
    for fname, code in DEFAULTS:
        target = acc(cid, code)
        field = env['ir.model.fields']._get('product.category', fname)
        row = Def.search([('field_id', '=', field.id), ('company_id', '=', cid), ('user_id', '=', False), ('condition', '=', False)])
        cur = json.loads(row.json_value) if row else None
        if cur == target.id:
            continue
        chg('[%s] %s: %s -> %s' % (company(cid).name, fname, AA.browse(cur).with_company(cid).code if cur else '-', target.code))
        Def.set('product.category', fname, target.id, company_id=cid)
# Odoo 19: producto sin categoría -> cuenta de gasto/ingreso (y valoración) definidas en la propia compañía
for cid in CIAS:
    c = company(cid)
    for fname, code in (('expense_account_id', DEF_EXPENSE), ('income_account_id', DEF_INCOME), ('account_stock_valuation_id', DEF_STOCK)):
        target = acc(cid, code)
        if c[fname] != target:
            chg('[%s] compañía.%s: %s -> %s' % (c.name, fname, c[fname].with_company(c).code or '-', code))
            c[fname] = target
# (las categorías no tienen valor propio; si alguna lo tuviera se avisa)
for fname, _ in DEFAULTS:
    CR.execute('SELECT count(*) FROM product_category WHERE %s IS NOT NULL' % fname)
    n = CR.fetchone()[0]
    if n:
        raise AssertionError('%s: %s categorías con valor propio; no se esperaba' % (fname, n))
env.invalidate_all()

# --------------------------------------------------------------------------------------------------
# 3. Productos
# --------------------------------------------------------------------------------------------------
log('3. Productos con cuenta propia')
managed = {}  # tmpl id -> (tmpl, código final de gasto)


def set_expense(p, cid, code):
    if p.company_id and p.company_id.id != cid:
        return
    a = acc(cid, code)
    cur = prod_acc(p, cid)
    if cur != a or not _own(p, cid):
        chg('[%s] %s: %s -> %s' % (company(cid).name, p.display_name, cur.code or '-', code))
        p.with_company(cid).property_account_expense_id = a


def _own(p, cid):
    env.flush_all()
    CR.execute("SELECT property_account_expense_id->>%s FROM product_template WHERE id=%s", (str(cid), p.id))
    r = CR.fetchone()
    return bool(r and r[0])


for spec, code in PRODUCT_TARGET:
    p = find_tmpl(spec)
    managed[p.id] = (p, code)
    for cid in CIAS:
        set_expense(p, cid, code)

# productos nuevos
clone_src = find_tmpl(CLONE_FROM)
for dcode, dname, acode in NEW_PRODUCTS:
    p = TPL.search([('default_code', '=', dcode)])
    if not p:
        p = clone_src.copy({'name': dname, 'default_code': dcode})
        created.append(('product.template', p.id))
        chg('producto «%s» [%s] creado (id %s)' % (dname, dcode, p.id))
    # impuesto 21% S de cada compañía (el producto es compartido y ET usa el suyo)
    taxes = env['account.tax']
    for cid in CIAS:
        t = env['account.tax'].search([('company_id', '=', cid), ('type_tax_use', '=', 'purchase'), ('name', '=', '21% S')])
        assert len(t) == 1, (cid, t.ids)
        taxes |= t
    if set(p.supplier_taxes_id.ids) != set(taxes.ids):
        chg('«%s»: impuestos de compra %s' % (dname, taxes.mapped('name')))
        p.supplier_taxes_id = [(6, 0, taxes.ids)]
    managed[p.id] = (p, acode)
    for cid in CIAS:
        set_expense(p, cid, acode)

# el resto de productos con cuenta propia en cualquier compañía: se replica el valor de la cía 1 en ET/RJB si falta
CR.execute("SELECT id FROM product_template WHERE property_account_expense_id IS NOT NULL")
for (pid,) in CR.fetchall():
    p = TPL.browse(pid)
    if pid not in managed:
        a1 = prod_acc(p, 1)
        managed[pid] = (p, a1.code if a1 else None)
for pid, (p, code) in sorted(managed.items()):
    if not code:
        continue
    for cid in CIAS:
        if not prod_acc(p, cid) or not _own(p, cid):
            set_expense(p, cid, code)

# plástico: un solo producto
keep = find_tmpl(('name', 'Impuesto al plástico'))
if not keep.landed_cost_ok:
    chg('«%s»: coste en destino activado' % keep.name)
    keep.landed_cost_ok = True
for spec in ARCHIVE_PRODUCTS:
    p = find_tmpl(spec)
    if p.active:
        chg('archivado duplicado %s (id %s)' % (p.display_name, p.id))
        p.active = False

# --------------------------------------------------------------------------------------------------
# 4. Diarios
# --------------------------------------------------------------------------------------------------
log('4. Diarios')
J = env['account.journal'].with_context(active_test=False)
for cid in CIAS:
    for jcode, acode in JOURNAL_DEFAULT.items():
        for j in J.search([('company_id', '=', cid), ('code', '=', jcode)]):
            if j.type not in ('sale', 'purchase'):
                continue
            a = acc(cid, acode)
            if j.with_company(cid).default_account_id != a:
                chg('[%s] diario %s (%s): cuenta por defecto %s -> %s' % (company(cid).name, j.code, j.name,
                                                                          j.with_company(cid).default_account_id.code or '-', acode))
                j.with_company(cid).default_account_id = a
# BNK1 de la cía 1: solo si no tiene apuntes
for j in J.search([('company_id', '=', 1), ('code', '=', 'BNK1')]):
    n = env['account.move.line'].search_count([('journal_id', '=', j.id)])
    if j.active and not n:
        chg('diario BNK1 archivado (sin apuntes)')
        j.active = False
    elif j.active:
        log('  ! BNK1 (cía 1, id %s) NO se archiva: tiene %s apuntes' % (j.id, n))
# DUAIM en RMS
d = J.search([('company_id', '=', 1), ('code', '=', 'DUAIM')])
if not d:
    d = env['account.journal'].create({'name': 'IVA importación (DUA, sin SII)', 'code': 'DUAIM', 'type': 'purchase',
                                       'company_id': 1, 'sii_enabled': False})
    created.append(('account.journal', d.id))
    chg('diario DUAIM creado (id %s, sin SII)' % d.id)
if d.sii_enabled:
    chg('DUAIM: SII desactivado')
    d.sii_enabled = False
if not d.active:
    chg('DUAIM reactivado')
    d.active = True
if d.with_company(1).default_account_id != acc(1, DEF_EXPENSE):
    chg('DUAIM: cuenta por defecto %s' % DEF_EXPENSE)
    d.with_company(1).default_account_id = acc(1, DEF_EXPENSE)

# --------------------------------------------------------------------------------------------------
# 5/6. Terceros y empleados
# --------------------------------------------------------------------------------------------------
log('5-6. Cuentas a pagar de terceros y empleados')
for pid, (code, why) in sorted(PLAN_PARTNERS.items()):
    p = PART.browse(pid)
    for cid in CIAS:
        a = acc(cid, code)
        cur = p.with_company(cid).property_account_payable_id
        env.flush_all()
        CR.execute("SELECT property_account_payable_id->>%s FROM res_partner WHERE id=%s", (str(cid), pid))
        own = CR.fetchone()[0]
        if cur == a and (own or code == '410000000'):
            continue  # ya correcto (410 puede venir del defecto de la compañía)
        chg('[%s] %s (id %s, %s): a pagar %s -> %s' % (company(cid).name, p.name, pid, why, cur.code or '-', code))
        p.with_company(cid).property_account_payable_id = a

env.flush_all()
log('CAMBIOS: %d' % changes[0])
if APPLY:
    env.cr.commit()
    log('APLICADO')
else:
    env.cr.rollback()
    log('SIMULACIÓN (rollback). APPLY=1 para aplicar')
print('@@CREATED@@' + json.dumps(created) + '@@ENDCREATED@@')
print('@@CHANGES@@%d' % changes[0])
