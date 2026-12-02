"""RMS · simulación (SIEMPRE con rollback) de facturas/gastos para ver las cuentas resultantes."""
env.cr.execute("SAVEPOINT sim")
Move = env['account.move']
TPL = env['product.template'].with_context(active_test=False, lang='es_ES')


def prod(spec):
    k, v = spec
    t = TPL.search([('default_code', '=', v)] if k == 'code' else [('name', '=', v)], limit=1)
    assert t, spec
    return t.product_variant_id


def show(title, m):
    print('== %s  [cía %s, diario %s, estado %s]' % (title, m.company_id.id, m.journal_id.code, m.state))
    for l in m.line_ids.sorted(lambda l: (l.display_type != 'product', l.id)):
        print('   %-12s %-48s D %9.2f  H %9.2f' % (l.account_id.with_company(m.company_id).code, (l.name or l.display_type or '')[:48], l.debit, l.credit))


def first_product(categ_name, cid=1):
    t = TPL.with_company(cid).search([('categ_id.name', '=', categ_name), ('type', '=', 'consu'), ('active', '=', True)], limit=1)
    return t.product_variant_id


try:
    c1 = env['res.company'].browse(1)
    J = env['account.journal']
    for title, pspec, partner_id, jcode, mtype in (
        ('COMPRA mercancía Meyer (Meyer Sound Lab Inc.)', ('categ', 'Meyer Sound'), 23394, 'FACTU', 'in_invoice'),
        ('COMPRA mercancía DiGiCo', ('categ', 'DiGiCo'), 22595, 'FACTU', 'in_invoice'),
        ('COMPRA producto sin categoría', ('nocateg', None), 22595, 'FACTU', 'in_invoice'),
        ('COMPRA transporte de compras (Altius, GTO-TRP)', ('code', 'GTO-TRP'), 27588, 'FACTU', 'in_invoice'),
        ('COMPRA plástico (Impuesto al plástico)', ('name', 'Impuesto al plástico'), 27588, 'FACTU', 'in_invoice'),
        ('COMPRA aranceles', ('name', 'Aranceles aduaneros'), 27588, 'FACTU', 'in_invoice'),
        ('COMPRA material informático (Amazon)', ('code', 'GTO-INFO'), 22595, 'FACTU', 'in_invoice'),
        ('COMPRA Juan Guerrero (servicios prof., acreedor)', ('code', 'GTO-PROF'), 22805, 'FACTU', 'in_invoice'),
        ('VENTA mercancía Meyer', ('categ', 'Meyer Sound'), 23394, 'A', 'out_invoice'),
        ('VENTA producto sin categoría', ('nocateg', None), 23394, 'A', 'out_invoice'),
    ):
        if pspec[0] == 'categ':
            p = first_product(pspec[1])
        elif pspec[0] == 'nocateg':
            p = env['product.product'].search([('categ_id', '=', False), ('type', '=', 'consu'), ('active', '=', True)], limit=1)
        else:
            p = prod(pspec)
        j = J.search([('company_id', '=', 1), ('code', '=', jcode)], limit=1)
        m = Move.with_company(c1).create({'move_type': mtype, 'partner_id': partner_id, 'journal_id': j.id,
                                          'invoice_date': '2026-12-02', 'ref': 'SIM',
                                          'invoice_line_ids': [(0, 0, {'product_id': p.id, 'quantity': 1, 'price_unit': 100.0})]})
        print('   producto:', p.display_name[:70], '| partner:', m.partner_id.name[:40])
        show(title, m)
    # ET: suministro eléctrico
    c2 = env['res.company'].browse(2)
    j = J.search([('company_id', '=', 2), ('code', '=', 'FACTU')], limit=1)
    m = Move.with_company(c2).create({'move_type': 'in_invoice', 'partner_id': 22595, 'journal_id': j.id, 'invoice_date': '2026-12-02',
                                      'invoice_line_ids': [(0, 0, {'product_id': prod(('code', 'GTO-ELEC')).id, 'quantity': 1, 'price_unit': 528.21})]})
    show('COMPRA suministro eléctrico (ET, cía 2)', m)
    # gasto de empleado (hotel, taxi)
    for emp_name, pcode in (('Pablo García', ('name', 'Hotel')), ('Pablo García', ('name', 'Taxi / Uber / Cabify')), ('Pablo García', ('code', 'MIL'))):
        emp = env['hr.employee'].search([('name', '=', emp_name)], limit=1)
        e = env['hr.expense'].with_company(c1).create({'name': 'SIM', 'employee_id': emp.id, 'product_id': prod(pcode).id,
                                                       'total_amount_currency': 100.0, 'payment_mode': 'own_account'})
        dest = env['account.account'].browse(e._get_expense_account_destination()).with_company(c1)
        src = e.product_id.product_tmpl_id._get_product_accounts()['expense'].with_company(c1)
        print('== GASTO EMPLEADO %s (%s): gasto %s -> deuda con empleado %s' % (emp_name, e.product_id.name, src.code, dest.code))
finally:
    env.cr.rollback()
    print('(rollback: nada se ha guardado)')
