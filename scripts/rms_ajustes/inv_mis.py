env.cr.execute("SET TRANSACTION READ ONLY")
print('MODS', env['ir.module.module'].search([('name','in',['mis_builder','l10n_es_mis_report','mis_builder_budget']),('state','=','installed')]).mapped('name'))
print('COMPANIES', [(c.id,c.name,c.chart_template, c.parent_id.id) for c in env['res.company'].with_context(active_test=False).search([])])
for r in env['mis.report'].search([]): print('TPL', r.id, r.name, len(r.kpi_ids))
for i in env['mis.report.instance'].with_context(active_test=False).search([]):
    print('INST', i.id, i.name, 'tpl=',i.report_id.name, 'multi=',i.multi_company, 'cias=',i.company_ids.ids, i.company_id.name, 'filters=',i.widget_show_filters, 'periods=',[(p.name,p.type,p.offset) for p in i.period_ids], 'seq?')
print('MENUS', [(m.id,m.complete_name,m.sequence) for m in env['ir.ui.menu'].search([('name','ilike','MIS')])])
print('ACT', [(a.id,a.name) for a in env['ir.actions.act_window'].search([('res_model','=','mis.report.instance')])][:5])
env.cr.rollback()
