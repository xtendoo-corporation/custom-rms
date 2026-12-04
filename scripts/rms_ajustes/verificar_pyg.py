"""Solo lectura (rollback): como María, abre/computa/exporta cada instancia por compañía y prueba el filtro analítico."""
import io
env.cr.execute("SET TRANSACTION READ ONLY")
maria = env['res.users'].search([('login', '=', 'm.carballar@rmsproaudio.com')], limit=1)
print('María:', maria.id, maria.name, 'cías', maria.company_ids.ids)
fallos = 0
for cid in maria.company_ids.ids:
    e = env(user=maria.id, context=dict(env.context, allowed_company_ids=[cid]))
    inst = e['mis.report.instance'].search([])
    vis = [(i.sequence, i.name) for i in inst]
    print('cía %s: visibles %s' % (cid, vis))
    for i in inst.filtered(lambda x: x.company_id.id == cid):
        try:
            res = i.compute()
            nrows = len(res['body'])
            vals = [c['val'] for r in res['body'] for c in r['cells'] if isinstance(c.get('val'), (int, float)) and c['val']]
            x = e.ref('mis_builder.xls_export'); xl = x._render(x.report_name, i.ids, {'dummy': True})
            p = e.ref('mis_builder.qweb_pdf_export'); ht = p._render_qweb_html(p.report_name, i.ids, {'dummy': True})
            print('   OK %-34s filas=%s celdas_con_valor=%s xlsx=%sB html/pdf=%sB' % (i.name[:34], nrows, len(vals), len(xl[0]), len(ht[0])))
        except Exception as ex:
            fallos += 1; print('   FALLO', i.name, repr(ex)[:200])
# filtro analítico: instancia PYMEs RMS con y sin analítica
e = env(user=maria.id, context=dict(env.context, allowed_company_ids=[1]))
i = e['mis.report.instance'].search([('company_id', '=', 1), ('name', 'like', 'PYMEs')], limit=1)
env.cr.execute("SELECT k::int, count(*) FROM account_move_line l, jsonb_object_keys(l.analytic_distribution) k WHERE l.company_id=1 AND l.parent_state='posted' GROUP BY 1 ORDER BY 2 DESC LIMIT 3")
aa = e['account.analytic.account'].browse([r[0] for r in env.cr.fetchall()])
print('analíticas', aa.mapped('name'))
def total(inst):
    res = inst.compute()
    return [(r['label'][:25], r['cells'][0]['val']) for r in res['body'] if r['cells'] and r['cells'][0].get('val') not in (None, 0, False)][:4]
print('sin filtro  ', total(i))
for a in aa[:2]:
    print('analítica', a.name, total(i.with_context(mis_analytic_domain=[('analytic_distribution', 'in', [a.id])])))
print('FALLOS', fallos)
env.cr.rollback()
