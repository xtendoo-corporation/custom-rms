"""B-cartera · Cuadro de amortización de un préstamo (hipoteca ET) como asientos en BORRADOR, uno por cuota.

Se ejecuta con `odoo shell -d BD < loan_schedule.py` (ver run_loan.sh). Sin APPLY=1 simula (rollback). Idempotente: nunca
borra ni toca un asiento publicado; si cambia una cuota en borrador la reescribe.
Cada cuota: debe capital (520 si vence en los 12 meses siguientes a la fecha de datos, 170 si no) + debe intereses (662),
haber banco (572). El préstamo no tiene módulo en Community: el cuadro se actualiza volviendo a pasar el CSV.
Variables: LOAN_CSV (fecha,intereses,capital,capital_pendiente,total_recibo,plazo), LOAN_COMPANY (id), LOAN_KEY,
  LOAN_NAME, LOAN_ACC_CP, LOAN_ACC_LP, LOAN_ACC_INT, LOAN_ACC_BANK, LOAN_PENDING (capital pendiente esperado), LOAN_REPORT.
"""
import csv
import os
from datetime import date
from decimal import Decimal

APPLY = os.environ.get('APPLY') == '1'
CID = int(os.environ['LOAN_COMPANY'])
KEY = os.environ.get('LOAN_KEY', 'hip')
NAME = os.environ.get('LOAN_NAME', 'Préstamo hipotecario')
ACC = {k: os.environ[v] for k, v in (('cp', 'LOAN_ACC_CP'), ('lp', 'LOAN_ACC_LP'), ('int', 'LOAN_ACC_INT'), ('bank', 'LOAN_ACC_BANK'))}
PEND = Decimal(os.environ['LOAN_PENDING'])
REPORT = os.environ.get('LOAN_REPORT', '/tmp/loan_report.csv')
MOD = 'sage_mig'
Move = env['account.move'].with_company(CID)
Acc = env['account.account'].with_company(CID)
acct = {}
for k, code in ACC.items():
    a = Acc.search([('code', '=', code)], limit=1)
    assert a, 'cuenta %s no existe en la sociedad %s' % (code, CID)
    acct[k] = a
journal = env['account.journal'].search([('company_id', '=', CID), ('type', '=', 'general')], order='id')
journal = journal.filtered(lambda j: j.code in ('Vario', 'MISC'))[:1] or journal[:1]
rows = list(csv.DictReader(open(os.environ['LOAN_CSV'], encoding='utf-8')))
report, stats = [], {'created': 0, 'updated': 0, 'unchanged': 0, 'conflict': 0}
cap_sum = Decimal(0)
for r in rows:
    d = date.fromisoformat(r['fecha'])
    cap, intr = Decimal(r['capital']), Decimal(r['intereses'])
    cap_sum += cap
    lines = [(acct['cp' if r['plazo'] == 'corto' else 'lp'], cap, 0), (acct['int'], intr, 0), (acct['bank'], 0, cap + intr)]
    lines = [(a, float(db), float(cr)) for a, db, cr in lines if db or cr]
    vals = {'move_type': 'entry', 'date': d, 'journal_id': journal.id, 'company_id': CID,
            'ref': '%s · cuota %s' % (NAME, d.strftime('%d/%m/%Y')),
            'line_ids': [(0, 0, {'account_id': a.id, 'name': '%s · cuota %s' % (NAME, d.isoformat()), 'debit': db, 'credit': cr})
                         for a, db, cr in lines]}
    xname = '%s_loan_%s_%s' % ('et' if CID == 2 else str(CID), KEY, d.strftime('%Y%m%d'))
    rec = env.ref('%s.%s' % (MOD, xname), raise_if_not_found=False)
    if not rec:
        m = Move.create(vals)
        env['ir.model.data'].create({'module': MOD, 'name': xname, 'model': 'account.move', 'res_id': m.id, 'noupdate': True})
        stats['created'] += 1
        continue
    cur = sorted((l.account_id.id, round(l.debit, 2), round(l.credit, 2)) for l in rec.line_ids)
    want = sorted((a.id, round(db, 2), round(cr, 2)) for a, db, cr in lines)
    if cur == want and rec.date == d:
        stats['unchanged'] += 1
    elif rec.state != 'draft':
        stats['conflict'] += 1
        report.append((xname, 'CONFLICT', 'asiento no en borrador'))
    else:
        rec.write({'date': d, 'line_ids': [(5, 0, 0)] + vals['line_ids']})
        stats['updated'] += 1
# control: capital del cuadro = capital pendiente = saldo de 170+520 en el asiento de apertura
bal = Decimal(0)
for k in ('cp', 'lp'):
    ml = env['account.move.line'].search([('account_id', '=', acct[k].id), ('company_id', '=', CID), ('parent_state', '=', 'posted')])
    bal += Decimal(str(round(sum(ml.mapped('credit')) - sum(ml.mapped('debit')), 2)))
print('RESULT cuotas=%d %s' % (len(rows), stats))
print('CTRL capital cuadro=%s pendiente_pool=%s saldo_170_520_publicado=%s %s' % (
    cap_sum, PEND, bal, 'OK' if cap_sum == PEND and bal == PEND else 'DIF'))
with open(REPORT, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['objeto', 'accion', 'detalle']); w.writerows(report)
    w.writerow(['resumen', 'stats', str(stats)])
if APPLY:
    env.cr.commit(); print('COMMITTED')
else:
    env.cr.rollback(); print('ROLLBACK (simulación)')
