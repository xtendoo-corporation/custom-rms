"""Comisiones (33) con OCA commission (sale_commission_oca + account_commission_oca) en la copia: comision 3 % sobre neto, agente de ensayo,
pedido -> factura -> liquidacion -> factura de comision. IDEMPOTENTE por client_order_ref."""
import datetime
E = env
com = E['commission'].search([('name','=','ENSAYO 3 % sobre neto')], limit=1) or E['commission'].create({'name':'ENSAYO 3 % sobre neto','commission_type':'fixed','fix_qty':3.0,'amount_base_type':'net_amount'})
ag = E['res.partner'].search([('name','=','ENSAYO Comercial Agente')], limit=1) or E['res.partner'].create({'name':'ENSAYO Comercial Agente','agent':True,'agent_type':'agent','commission_id':com.id,'settlement':'monthly','supplier_rank':1})
print('comision', com.name, com.commission_type, com.fix_qty, com.amount_base_type, '| agente', ag.name, ag.settlement)
cust = E['res.partner'].search([('name','=','ACUSTIC MENORCA S.L.')], limit=1)
P = E['product.product'].with_company(1)
prods = P.search([('default_code','in',('27242632424','1Gb single mode TRX'))])
so = E['sale.order'].with_company(1).search([('client_order_ref','=','ENSAYO-COMISION')], limit=1)
if not so:
    so = E['sale.order'].with_company(1).create({'partner_id': cust.id, 'client_order_ref':'ENSAYO-COMISION', 'company_id':1,
        'order_line': [(0,0,{'product_id': p.id, 'product_uom_qty': 2, 'agent_ids':[(0,0,{'agent_id':ag.id,'commission_id':com.id})]}) for p in prods]})
    so.action_confirm()
for l in so.order_line: print('  linea', l.product_id.default_code, 'neto', l.price_subtotal, 'agentes', [(a.agent_id.name, a.amount) for a in l.agent_ids])
inv = so.invoice_ids[:1] or so._create_invoices()
if inv.state == 'draft': inv.action_post()
print('FACTURA', inv.name, inv.state, [(a.agent_id.name, a.amount, a.settled) for a in inv.invoice_line_ids.mapped('agent_ids')])
w = E['commission.make.settle'].create({'settlement_type':'sale_invoice','date_to': datetime.date(2027,1,1), 'agent_ids': [(6,0,ag.ids)]}) if 'agent_ids' in E['commission.make.settle']._fields else None
w.action_settle()
st = E['commission.settlement'].search([('agent_id','=',ag.id)])
print('LIQUIDACION', [(s.display_name, s.date_from, s.date_to, s.total, s.state) for s in st])
if st and not st.invoice_id:
    mk = E['commission.make.invoice'].with_context(active_ids=st.ids, active_model='commission.settlement').create({'journal_id': E['account.journal'].search([('type','=','purchase'),('company_id','=',1)], limit=1).id, 'product_id': E['product.product'].search([('name','ilike','comisi')], limit=1).id or E['product.product'].search([('type','=','service')], limit=1).id, 'date': datetime.date(2026,12,31)})
    try: mk.button_create(); print('FACTURA COMISION', st.invoice_id.name, st.invoice_id.amount_total, st.invoice_id.state)
    except Exception as e: print('make.invoice FALLO', str(e)[:300])
E.cr.commit()
