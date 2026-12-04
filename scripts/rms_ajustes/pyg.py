"""RMS · P&G MIS Builder por compañía (Dani, 2-dic): instancias «P&G PYMEs · <cía>» y «P&G Completo · <cía>» para TODAS las
compañías. Por defecto (sequence menor, sale la primera en la lista) PYMEs; en Meyer Sound España (id 4) la Completa.
IDEMPOTENTE; APPLY=1 confirma, sin él rollback. SNAPSHOT=1 vuelca el estado previo de las instancias existentes.
Cambiar el defecto de una cía = cambiar el campo «Secuencia» de las dos instancias (o arrastrar en la lista).
Instancias de una sola compañía (company_id=cía, multi_company False): se abren y exportan (PDF/XLSX) por compañía, con filtro
de analítica (widget_show_filters). La instancia consolidada preexistente (id 1, multicompañía) pasa a sequence 9000 y se renombra."""
import json, os
APPLY = bool(os.environ.get('APPLY'))
I = env['mis.report.instance'].with_context(active_test=False)
R = env['mis.report']
ch = [0]
SHORT = {1: 'RMS', 2: 'ET', 3: 'RJB', 4: 'Meyer', 5: 'EC', 6: 'ESAMA', 7: 'ATA', 8: 'Pyme Coaching'}
TPL = {'PYMEs': 'Pérdidas y ganancias PYMEs (PGCE 2008)', 'Completo': 'Pérdidas y ganancias completo (PGCE 2008)'}
CONSOL_OLD = 'Pérdidas y ganancias PYMEs · filtrable por analítica'
CONSOL_NEW = 'P&G PYMEs · consolidado (compañías activas) · filtrable por analítica'
if os.environ.get('SNAPSHOT'):
    print('@@SNAP@@' + json.dumps([dict(id=i.id, name=i.name, sequence=i.sequence) for i in I.search([])]) + '@@ENDSNAP@@')
tpl = {k: R.search([('name', '=', v)]) for k, v in TPL.items()}
for k, t in tpl.items():
    assert len(t) == 1, (k, t)
cias = env['res.company'].with_context(active_test=False).search([], order='id')
for c in cias:
    for key in ('PYMEs', 'Completo'):
        default = 'Completo' if c.id == 4 else 'PYMEs'
        seq = c.id * 10 + (0 if key == default else 1)
        name = 'P&G %s · %s' % (key, SHORT.get(c.id, c.name))
        inst = I.search([('report_id', '=', tpl[key].id), ('company_id', '=', c.id), ('multi_company', '=', False)])
        if len(inst) > 1:
            raise AssertionError('instancias duplicadas %s' % inst.ids)
        if not inst:
            ch[0] += 1
            print('  [crear] %s (seq %s)' % (name, seq))
            I.create({
                'name': name, 'report_id': tpl[key].id, 'company_id': c.id, 'multi_company': False,
                'sequence': seq, 'widget_show_filters': True, 'comparison_mode': True, 'target_move': 'posted',
                'period_ids': [
                    (0, 0, {'name': 'Año actual', 'mode': 'relative', 'type': 'y', 'offset': 0, 'duration': 1, 'sequence': 10}),
                    (0, 0, {'name': 'Año anterior', 'mode': 'relative', 'type': 'y', 'offset': -1, 'duration': 1, 'sequence': 20}),
                ]})
            continue
        vals = {}
        if inst.name != name: vals['name'] = name
        if inst.sequence != seq: vals['sequence'] = seq
        if not inst.widget_show_filters: vals['widget_show_filters'] = True
        if vals:
            ch[0] += 1; print('  [ajustar] %s %s' % (inst.id, vals)); inst.write(vals)
old = I.search([('name', 'in', (CONSOL_OLD, CONSOL_NEW)), ('multi_company', '=', True)])
for i in old:
    vals = {k: v for k, v in (('name', CONSOL_NEW), ('sequence', 9000)) if i[k] != v}
    if vals:
        ch[0] += 1; print('  [ajustar consolidada] %s %s' % (i.id, vals)); i.write(vals)
env.flush_all()
print('CAMBIOS: %d' % ch[0])
if APPLY:
    env.cr.commit(); print('APLICADO')
else:
    env.cr.rollback(); print('SIMULACIÓN (rollback)')
