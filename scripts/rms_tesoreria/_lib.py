# Librería común de los ensayos de tesorería/cierre (se antepone al script en odoo shell). SOLO LOCAL.
import base64, datetime as dt, os
COMMIT = os.environ.get('COMMIT', '1') == '1'
CID = int(os.environ.get('CID', '1'))
USER = int(os.environ.get('UID_TEST', '35'))   # 35 = María Carballar (contable). Jorge (17) no tiene grupos de contabilidad.
env = env(user=USER, su=(USER == 1), context=dict(env.context, allowed_company_ids=[CID], lang='es_ES'))   # UID_TEST=1 -> superusuario (configuración/administrador)
RES = []
def R(ok, msg):
    RES.append((ok, msg)); print(('OK    ' if ok else 'FALLO ') + msg)
def D(s): return dt.date.fromisoformat(s)
def acc(code):
    a = env['account.account'].sudo().search([('code', '=', code), ('company_ids', 'in', CID)], limit=1)
    assert a, 'cuenta %s no existe' % code
    return a
def partner(name):
    p = env['res.partner'].with_context(active_test=False).search([('name', '=', name)], limit=1)
    assert p, 'tercero %s' % name
    return p
def set_rate(cur, date, rate):
    C = env['res.currency'].search([('name', '=', cur)])
    r = env['res.currency.rate'].sudo().search([('currency_id', '=', C.id), ('name', '=', D(date)), ('company_id', '=', CID)])
    if r: r.rate = rate
    else: env['res.currency.rate'].sudo().create({'currency_id': C.id, 'name': D(date), 'rate': rate, 'company_id': CID})
def mkinv(kind, pname, date, due, lines, cur='EUR', ref=None):
    """kind in_invoice/out_invoice; lines=[(texto, importe, cuenta_codigo, [impuestos nombre-like])]"""
    jt = 'purchase' if kind == 'in_invoice' else 'sale'
    j = env['account.journal'].search([('type', '=', jt), ('company_id', '=', CID)], order='id', limit=1)
    if kind == 'out_invoice':
        j = env['account.journal'].search([('code', '=', 'A'), ('company_id', '=', CID)], limit=1) or j
    vals = {'move_type': kind, 'partner_id': partner(pname).id, 'invoice_date': D(date), 'date': D(date),
            'invoice_date_due': D(due), 'journal_id': j.id, 'currency_id': env['res.currency'].search([('name', '=', cur)]).id,
            'ref': ref, 'invoice_payment_term_id': False, 'invoice_line_ids': []}
    for (txt, price, code, taxes) in lines:
        tx = []
        for t in taxes:
            tt = env['account.tax'].search([('name', 'ilike', t), ('company_id', '=', CID), ('type_tax_use', '=', 'purchase' if kind == 'in_invoice' else 'sale')], limit=1)
            assert tt, 'impuesto %s' % t
            tx.append(tt.id)
        vals['invoice_line_ids'].append((0, 0, {'name': txt, 'quantity': 1, 'price_unit': price, 'account_id': acc(code).id, 'tax_ids': [(6, 0, tx)]}))
    m = env['account.move'].create(vals)
    m.action_post()
    return m
# ---- Norma 43 -------------------------------------------------------------------------------
def _n(v, w): return ('%0*d' % (w, int(round(v * 100)))) if w == 14 else '%0*d' % (w, v)
def n43(entidad, oficina, cuenta10, f_ini, f_fin, saldo_ini, divisa, nombre, movs):
    """movs=[(fecha_yyyy-mm-dd, importe(+haber/-debe), concepto_c, texto1, texto2, ref1)] -> texto N43"""
    sg = lambda v: '1' if v < 0 else '2'
    ymd = lambda s: s.replace('-', '')[2:]
    L = []
    L.append('11' + entidad + oficina + cuenta10 + ymd(f_ini) + ymd(f_fin) + sg(saldo_ini) + _n(abs(saldo_ini), 14) + divisa + '3' + nombre[:26].ljust(26))
    nd = nh = 0; deb = hab = 0.0
    for (f, imp, cc, t1, t2, ref) in movs:
        if imp < 0: nd += 1; deb += -imp
        else: nh += 1; hab += imp
        L.append('22    ' + oficina + ymd(f) + ymd(f) + cc + '000' + sg(imp) + _n(abs(imp), 14) + '0000000000' + ref[:12].ljust(12) + ''.ljust(12))
        L.append('2301' + t1[:35].ljust(35) + t2[:35].ljust(35))
    fin = round(saldo_ini + hab - deb, 2)
    L.append('33' + entidad + oficina + cuenta10 + '%05d' % nd + _n(deb, 14) + '%05d' % nh + _n(hab, 14) + sg(fin) + _n(abs(fin), 14) + divisa)
    L.append('88' + '9' * 18 + '%06d' % (len(L)))
    return '\n'.join(L) + '\n'
def import_n43(journal, text, name='extracto.n43'):
    W = env['account.statement.import'].with_context(journal_id=journal.id).create(
        {'statement_file': base64.b64encode(text.encode('latin-1')), 'statement_filename': name})
    return W.import_file_button()
def lines_of(journal, date_from=None):
    dom = [('journal_id', '=', journal.id)]
    return env['account.bank.statement.line'].search(dom, order='date,id')
def conciliar(st, mls=None):
    """Como el usuario en Contabilidad > Conciliación: abre la línea, añade apuntes y pulsa Conciliar."""
    st.reconcile_data_info = st._default_reconcile_data()
    for ml in (mls or []):
        st._add_account_move_line(ml)
    ok = st.reconcile_data_info.get('can_reconcile')
    if ok: st.reconcile_bank_line()
    return ok
def open_lines(partner_, move):
    return move.line_ids.filtered(lambda l: l.account_id.account_type in ('asset_receivable', 'liability_payable') and not l.reconciled)
def fin():
    if COMMIT: env.cr.commit()
    else: env.cr.rollback()
    bad = [m for ok, m in RES if not ok]
    print('== RESUMEN: %d OK, %d FALLO ==' % (len(RES) - len(bad), len(bad)))
def ensure_model(name, account_code, label=None, tax=None):
    M = env['account.reconcile.model'].sudo()
    m = M.search([('name', '=', name), ('company_id', '=', CID)], limit=1)
    if not m:
        m = M.create({'name': name, 'company_id': CID, 'trigger': 'manual',
                      'line_ids': [(0, 0, {'account_id': acc(account_code).id, 'amount_type': 'percentage', 'amount_string': '100', 'label': label or name})]})
    return m
def apply_model(st, model):
    st.reconcile_data_info = st._default_reconcile_data()
    st.manual_model_id = model
    st._onchange_manual_model_id()
    ok = st.reconcile_data_info.get('can_reconcile')
    if ok: st.reconcile_bank_line()
    return ok
def get_st(ref):
    return env['account.bank.statement.line'].search([('ref', '=', ref), ('company_id', '=', CID)], limit=1)
