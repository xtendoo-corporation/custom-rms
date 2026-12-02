# Recorre como María los pasos de la guía afectados (1-5, 8, 12, 13): menú visible + acción abre + datos legibles.
U = env['res.users'].search([('login', '=', 'm.carballar@rmsproaudio.com')]).id
cias = env['res.company'].sudo().search([])
e = env(user=U, context={'allowed_company_ids': cias.ids, 'lang': 'es_ES'})
vis = e['ir.ui.menu']._visible_menu_ids()
def paso(n, menu, modelo, dom=None, esperado=None, extra=None):
    try:
        m = env.ref(menu, raise_if_not_found=False) or env['ir.ui.menu'].sudo().search([('action', 'in', ['ir.actions.act_window,%d' % a for a in env['ir.actions.act_window'].sudo().search([('res_model', '=', modelo)]).ids])], limit=1)
        ok_menu = m.id in vis
        e[modelo].check_access('read')
        cnt = e[modelo].with_context(active_test=True).search_count(dom or [])
        if extra: extra()
        ok = ok_menu and (esperado is None or cnt >= esperado)
        print(('OK    ' if ok else 'FAIL  ') + 'paso %s: menú=%s datos=%d' % (n, ok_menu, cnt))
    except Exception as ex:
        print('FAIL  paso %s: %r' % (n, str(ex)[:120]))
def sii():
    r = e['res.company'].search([('sii_enabled', '=', True)])
    print('INFO paso 13: compañías con SII legibles=%s' % r.mapped('name'))
    e['res.company'].browse(1).read(['sii_enabled', 'sii_test', 'sii_method'])
paso('1 Compañías', 'base.menu_action_res_company_form', 'res.company', None, 8)
paso('2 Plan contable', 'account.menu_action_account_form', 'account.account', None, 1000)
paso('3 Diarios (ventas)', 'account.menu_action_account_journal_form', 'account.journal', [('type', '=', 'sale')], 12)
paso('4a Diarios banco', 'account.menu_action_account_journal_form', 'account.journal', [('type', 'in', ('bank', 'cash'))], 20)
paso('4b Cuentas bancarias', 'contacts.menu_action_res_partner_bank_form', 'res.partner.bank', None, 100)
paso('5a Condiciones de pago', 'account.menu_action_payment_term_form', 'account.payment.term', None, 46)
paso('5b Modos de pago', 'account_payment_mode.menu_account_payment_mode_form', 'account.payment.mode', None, 54)
paso('8 Cuentas analíticas', 'account.account_analytic_def_account', 'account.analytic.account', None, 35)
paso('12 Calendario fiscal', 'project.menu_main_pm', 'project.task', [('project_id.name', 'ilike', 'Calendario fiscal')], 78)
paso('13 SII (compañía)', 'base.menu_action_res_company_form', 'res.company', None, 8, sii)
