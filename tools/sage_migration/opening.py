"""B7 · Asiento de apertura 01/01/2027 (balance + cartera). Idempotente, nunca borra.

Se ejecuta con `odoo shell -d BD < opening.py` (ver run_opening.sh). Sin APPLY=1 simula y hace rollback.
Solo el asiento de apertura: NO se importa histórico de apuntes.

Modos (OPEN_MODE):
  provisional  asiento sage_mig.<cia>_open_prov con el balance pre-cierre (enero). Si cambia la entrada se reescribe
               (borrador -> líneas -> publicar) salvo que tenga líneas conciliadas (CONFLICT).
  ajuste       tras el cierre de Sage: asiento sage_mig.<cia>_open_adj = definitivo - provisional, por clave
               (cuenta, tercero, nombre, vencimiento, divisa). El provisional no se toca. Sin diferencias -> sin asiento.

Variables: OPEN_BALANCE, OPEN_CARTERA (CSV), OPEN_MODE, OPEN_DATE (2027-01-01), OPEN_COMPANIES ('1:rms,2:et,3:rjb'),
           OPEN_LIB (carpeta con opening_common.py), OPEN_REPORT (CSV de detalle), APPLY=1.
Regla IVA: subcuentas 472*/477*/4750*/4751* se agregan a la cuenta base de Odoo.
"""
import csv
import os
import sys
from collections import defaultdict
from datetime import date

sys.path.insert(0, os.environ['OPEN_LIB'])
import opening_common as oc  # noqa: E402

APPLY = os.environ.get('APPLY') == '1'
MODE = os.environ.get('OPEN_MODE', 'provisional')
assert MODE in ('provisional', 'ajuste')
ODATE = date.fromisoformat(os.environ.get('OPEN_DATE', '2027-01-01'))
COMPANIES = [x.split(':') for x in os.environ.get('OPEN_COMPANIES', '1:rms,2:et,3:rjb').split(',') if x]
REPORT = os.environ.get('OPEN_REPORT', '/tmp/sage_opening_report.csv')
bal_all = oc.read_csv(os.environ['OPEN_BALANCE'])
cart_all = oc.read_csv(os.environ['OPEN_CARTERA'])
Imd = env['ir.model.data'].sudo()
detail = []
totals = defaultdict(int)
failed = False


def log(cia, action, what, info=''):
    detail.append([cia, MODE, action, what, info])


def get_xml(name, model):
    d = Imd.search([('module', '=', 'sage_mig'), ('model', '=', model), ('name', '=', name)], limit=1)
    return env[model].browse(d.res_id).exists() if d else env[model]


def set_xml(name, rec):
    Imd.create({'module': 'sage_mig', 'name': name, 'model': rec._name, 'res_id': rec.id, 'noupdate': True})


def sig(account_id, partner_id, name, venc, cur_id, bal, amt):
    return (account_id, partner_id or 0, name, venc or '', cur_id, str(oc.q2(bal)), str(oc.q2(amt)))


def move_sig(move):
    s = defaultdict(lambda: [oc.ZERO, oc.ZERO])
    for l in move.line_ids:
        k = (l.account_id.id, l.partner_id.id or 0, l.name, l.date_maturity.isoformat() if l.date_maturity else '',
             l.currency_id.id)
        s[k][0] += oc.q2(l.balance)
        s[k][1] += oc.q2(l.amount_currency)
    return s


def to_cmds(keyed, journal_cur):
    cmds = []
    for (acc_id, p_id, name, venc, cur_id), (bal, amt) in sorted(keyed.items(), key=lambda kv: str(kv[0])):
        v = {'account_id': acc_id, 'name': name, 'debit': float(bal) if bal > 0 else 0.0,
             'credit': float(-bal) if bal < 0 else 0.0, 'currency_id': cur_id, 'amount_currency': float(amt)}
        if p_id:
            v['partner_id'] = p_id
        if venc:
            v['date_maturity'] = venc
        cmds.append((0, 0, v))
    return cmds


def has_reconciled(move):
    return any(l.matched_debit_ids or l.matched_credit_ids for l in move.line_ids)


def write_move(company, cia, xname, keyed, ref, journal):
    """Crea o actualiza el asiento xname con las líneas keyed. Devuelve acción."""
    Move = env['account.move'].with_company(company)
    mv = get_xml('%s_%s' % (cia, xname), 'account.move')
    new = {k: (oc.q2(b), oc.q2(a)) for k, (b, a) in keyed.items() if b or a}
    if mv:
        cur = {k: (b, a) for k, (b, a) in move_sig(mv).items() if b or a}
        if cur == new and mv.state == 'posted' and mv.date == ODATE:
            log(cia, 'UNCHANGED', xname, '%d líneas' % len(new))
            return 'unchanged'
        if mv.state == 'posted' and has_reconciled(mv):
            log(cia, 'CONFLICT', xname, 'asiento con líneas conciliadas: no se reescribe')
            return 'conflict'
        if not new:
            if mv.state != 'cancel':
                if mv.state == 'posted':
                    mv.button_draft()
                mv.button_cancel()
                log(cia, 'CANCEL', xname, 'sin diferencias: asiento anulado (no se borra)')
                return 'updated'
            return 'unchanged'
        if mv.state == 'cancel':
            mv.button_draft()
        elif mv.state == 'posted':
            mv.button_draft()
        mv.write({'date': ODATE, 'ref': ref, 'line_ids': [(5, 0, 0)] + to_cmds(new, None)})
        mv.action_post()
        log(cia, 'UPDATE', xname, '%d líneas' % len(new))
        return 'updated'
    if not new:
        log(cia, 'UNCHANGED', xname, 'sin diferencias: no se crea asiento')
        return 'unchanged'
    mv = Move.create({'move_type': 'entry', 'journal_id': journal.id, 'date': ODATE, 'ref': ref,
                      'company_id': company.id, 'line_ids': to_cmds(new, None)})
    mv.action_post()
    set_xml('%s_%s' % (cia, xname), mv)
    log(cia, 'CREATE', xname, '%d líneas, %s' % (len(new), mv.name))
    return 'created'


pidx = oc.partner_index(env)
cache = {}
for cid, cia in COMPANIES:
    company = env['res.company'].browse(int(cid))
    brows = [r for r in bal_all if oc.company_of(r) == int(cid)]
    crows = [r for r in cart_all if oc.company_of(r) == int(cid)]
    if not brows:
        print('RESULT cia=%s SKIP sin balance' % cia)
        continue
    T = oc.build_target(brows, crows)
    errors = list(T['errors'])
    for g, sage, cart, diff in T['controls']:
        if diff:
            errors.append((0, 'control', 'grupo %s: balance %s != cartera %s (dif %s)' % (g, sage, cart, diff)))
    if T['total']:
        errors.append((0, 'control', 'asiento descuadrado: %s' % T['total']))
    # resolver cuentas y terceros
    keyed = defaultdict(lambda: [oc.ZERO, oc.ZERO])
    ccur = company.currency_id
    curs = {c.name: c for c in env['res.currency'].with_context(active_test=False).search([])}
    for l in T['lines']:
        acc = oc.resolve_account(env, company, cia, l['account'], cache)
        if not acc:
            errors.append((0, 'cuenta', 'no existe la cuenta %s en %s (¿B3 aplicado?)' % (l['account'], cia)))
            continue
        pid = None
        if l['nif']:
            pid = pidx.find(l['nif'])
            if not pid:
                errors.append((0, 'tercero', 'NIF sin contacto en Odoo (cuenta %s, %s)' % (l['account'], l['name'])))
                continue
        cur = curs.get(l['divisa'], ccur)
        k = (acc.id, pid or 0, l['name'], l['venc'].isoformat() if l['venc'] else '', cur.id)
        keyed[k][0] += l['balance']
        keyed[k][1] += l['amount_currency']
    st = T['stats']
    totals['balance_leidas'] += st['balance'].get('leidas', 0)
    totals['balance_descartadas'] += st['balance'].get('descartadas', 0)
    totals['cartera_leidas'] += st['cartera'].get('leidas', 0)
    totals['cartera_descartadas'] += st['cartera'].get('descartadas', 0)
    for e in errors:
        log(cia, 'ERROR', '%s fila %s' % (e[1], e[0]), e[2])
    if errors:
        failed = True
        print('RESULT cia=%s ERROR errores=%d (ver informe) balance=%s cartera=%s'
              % (cia, len(errors), st['balance'], st['cartera']))
        continue
    # diario APE
    jr = get_xml('%s_jrn_APE' % cia, 'account.journal')
    if not jr:
        jr = env['account.journal'].with_company(company).search([('company_id', '=', company.id), ('code', '=', 'APE')],
                                                                   limit=1)
        if not jr:
            jr = env['account.journal'].with_company(company).create(
                {'name': 'Apertura', 'code': 'APE', 'type': 'general', 'company_id': company.id})
            log(cia, 'CREATE', 'journal APE')
            totals['journals_created'] += 1
        set_xml('%s_jrn_APE' % cia, jr)
    if MODE == 'provisional':
        res = write_move(company, cia, 'open_prov', keyed,
                         'APERTURA %s (provisional)' % ODATE.year, jr)
    else:
        prov = get_xml('%s_open_prov' % cia, 'account.move')
        if not prov or prov.state != 'posted':
            log(cia, 'ERROR', 'ajuste', 'no hay apertura provisional publicada (ejecutar modo provisional antes)')
            failed = True
            print('RESULT cia=%s ERROR sin provisional' % cia)
            continue
        base = {k: (b, a) for k, (b, a) in move_sig(prov).items()}
        diff = {}
        for k in set(base) | set(keyed):
            b0, a0 = base.get(k, (oc.ZERO, oc.ZERO))
            b1, a1 = keyed.get(k, (oc.ZERO, oc.ZERO))
            if oc.q2(b1 - b0) or oc.q2(a1 - a0):
                diff[k] = (oc.q2(b1 - b0), oc.q2(a1 - a0))
        res = write_move(company, cia, 'open_adj', diff,
                         'AJUSTE APERTURA %s (cierre Sage)' % ODATE.year, jr)
        log(cia, 'INFO', 'diferencias', '%d claves; suma %s' % (len(diff), sum((v[0] for v in diff.values()), oc.ZERO)))
    totals[res] += 1
    print('RESULT cia=%s mode=%s %s lineas=%d balance=%s cartera=%s controles_ok=%d' % (
        cia, MODE, res, len(keyed), st['balance'], st['cartera'], len(T['controls'])))

if failed:
    env.cr.rollback()
    print('ROLLBACK (errores: nada aplicado)')
elif APPLY:
    env.cr.commit()
    print('COMMITTED')
else:
    env.cr.rollback()
    print('ROLLBACK (simulación; APPLY=1 para aplicar)')
print('TOTALS %s' % dict(totals))
with open(REPORT, 'w', newline='', encoding='utf-8') as f:
    csv.writer(f).writerows([['cia', 'modo', 'accion', 'objeto', 'detalle']] + detail)
print('DETAIL %s (%d líneas)' % (REPORT, len(detail)))
