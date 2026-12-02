"""RRHH/otros (36,37,38,39): comprobacion de flujo en la copia. Gastos de empleado (hotel Coll; empleado->465), asistencias, ausencias, flota."""
import datetime
E = env
H = E['hr.expense']
print('metodos gasto:', [m for m in dir(H) if m.startswith('action_') ][:25])
emp = E['hr.employee'].search([('user_id','=',24)], limit=1) or E['hr.employee'].search([('name','ilike','Jorge')], limit=1)
print('empleado', emp.name, emp.work_contact_id.name, 'cta pagar', emp.work_contact_id.property_account_payable_id.code, 'cia', emp.company_id.id)
pr = E['product.product'].search([('default_code','=','GTO-HOTEL')], limit=1)
print('producto', pr.name, 'can_be_expensed', pr.can_be_expensed, 'cta gasto', pr.property_account_expense_id.code or pr.categ_id.property_account_expense_categ_id.code, 'imp', pr.supplier_taxes_id.filtered(lambda t: t.company_id.id==1).mapped('name'))
if pr and not pr.can_be_expensed: pr.can_be_expensed = True
ex = H.with_user(emp.user_id).with_company(1).create({'name':'ENSAYO Hotel Granada 16-19/11 (Coll)','employee_id':emp.id,'product_id':pr.id,'total_amount_currency':178.20,'date':datetime.date(2026,11,19),'payment_mode':'own_account'})
print('gasto', ex.name, ex.state, 'total', ex.total_amount, 'imp', ex.tax_amount if 'tax_amount' in ex._fields else '', 'tax_ids', ex.tax_ids.mapped('name'))
ex.sudo().action_submit()
print('enviado', ex.state)
try: ex.sudo().action_approve(); print('aprobado', ex.state)
except Exception as e: print('approve FALLO', str(e)[:200])
try:
    act = ex.sudo().action_post()
    W = E[act['res_model']].with_context(act.get('context') or {}).sudo()
    w = W.create({}) 
    w.action_post_entry()
    mv = ex.account_move_id
    print('contabilizado', ex.state, '| asiento', mv.name, mv.state, [(l.account_id.code, round(l.debit,2), round(l.credit,2), l.partner_id.name) for l in mv.line_ids])
except Exception as e: print('post FALLO', str(e)[:300])
# gasto pagado por la empresa (tarjeta VISA del titular)
ex2 = H.sudo().with_company(1).create({'name':'ENSAYO Taxi (VISA empresa)','employee_id':emp.id,'product_id':E['product.product'].search([('default_code','=','TRANS & ACC')],limit=1).id,'total_amount_currency':25.0,'date':datetime.date(2026,11,20),'payment_mode':'company_account'})
ex2.action_submit(); ex2.action_approve()
try:
    ex2.action_post(); mv = ex2.account_move_id
    print('GASTO EMPRESA', ex2.state, [(l.account_id.code, round(l.debit,2), round(l.credit,2)) for l in mv.line_ids], '| diario', mv.journal_id.code)
except Exception as e: print('gasto empresa FALLO', str(e)[:300])
# --- asistencias (36)
A = E['hr.attendance']
a = A.sudo().create({'employee_id': emp.id, 'check_in': datetime.datetime(2026,12,2,7,0), 'check_out': datetime.datetime(2026,12,2,15,30)})
print('ASISTENCIA', emp.name, a.check_in, a.check_out, 'horas', round(a.worked_hours,2))
print('   modulo telefono xtendoo:', E['ir.module.module'].search([('name','=','xtendoo_hr_attendance_phone')]).state, '| modo kiosko/ajustes:', E['res.config.settings'].default_get(['attendance_kiosk_mode']) if 'attendance_kiosk_mode' in E['res.config.settings']._fields else '')
# --- ausencias (37)
Lt = E['hr.leave.type'].search([('name','=','Paid Time Off')], limit=1)
print('tipo vacaciones', Lt.name, Lt.requires_allocation, Lt.leave_validation_type)
al = E['hr.leave.allocation'].sudo().search([('employee_id','=',emp.id),('holiday_status_id','=',Lt.id)], limit=1)
if not al:
    al = E['hr.leave.allocation'].sudo().create({'name':'ENSAYO vacaciones 2026','employee_id':emp.id,'holiday_status_id':Lt.id,'number_of_days':22,'date_from':datetime.date(2026,1,1)}); al.action_approve()
print('asignacion previa', al.number_of_days if al else None)
lv = E['hr.leave'].sudo().create({'employee_id': emp.id, 'holiday_status_id': Lt.id, 'request_date_from': datetime.date(2026,12,28), 'request_date_to': datetime.date(2026,12,30)})
print('AUSENCIA', lv.state, lv.number_of_days)
try: lv.sudo().action_approve(); print('   aprobada', lv.state)
except Exception as e: print('   approve FALLO', str(e)[:200])
print('festivos publicos disponibles en repo:', bool(E['ir.module.module'].search([('name','=','hr_holidays_public')])))
# --- flota (39)
for v in E['fleet.vehicle'].search([], limit=3): print('VEHICULO', v.name, v.driver_id.name, v.state_id.name, 'contratos', v.log_contracts.mapped('name')[:2])
print('tipos contrato flota:', E['fleet.service.type'].search([]).mapped('name')[:6], '| contratos vigentes', E['fleet.vehicle.log.contract'].search_count([('state','=','open')]))
E.cr.rollback()
