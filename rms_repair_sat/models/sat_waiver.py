from odoo import Command, fields, models
from odoo.exceptions import AccessError, UserError


class SatWaiverMixin(models.AbstractModel):
    _name = 'rms.sat.waiver.mixin'
    _description = 'Autorización para perdonar un cargo SAT'

    rms_waiver_state = fields.Selection([('requested', 'Solicitada'), ('approved', 'Autorizada'),
                                         ('rejected', 'Rechazada')], string='Condonación', copy=False, tracking=True)
    rms_waiver_reason = fields.Text(string='Motivo de la solicitud', copy=False, tracking=True)
    rms_waiver_approver_id = fields.Many2one('res.users', string='Autorizada o rechazada por', copy=False, readonly=True, tracking=True)
    rms_waiver_date = fields.Datetime(string='Fecha de decisión', copy=False, readonly=True, tracking=True)

    def write(self, vals):
        protected = {'rms_waiver_state', 'rms_waiver_reason', 'rms_waiver_approver_id', 'rms_waiver_date'}
        if protected.intersection(vals) and not self.env.su:
            raise AccessError('La condonación solo puede cambiarse mediante sus acciones.')
        return super().write(vals)

    def _rms_waiver_invoice(self):
        raise NotImplementedError()

    def action_rms_request_waiver(self):
        self.ensure_one()
        if not (self.env.user.has_group('rms_repair_sat.group_sat_technician') or
                self.env.user.has_group('custom.comerciales')):
            raise AccessError('Solo el comercial o el personal SAT pueden solicitar la condonación.')
        self.check_access('read')
        invoice = self.sudo()._rms_waiver_invoice()
        if not invoice or invoice.state != 'draft':
            raise UserError('Debe existir una factura de cargo en borrador.')
        if self.rms_waiver_state in ('requested', 'approved'):
            raise UserError('Ya hay una solicitud pendiente o autorizada.')
        return {'type': 'ir.actions.act_window', 'name': 'Pedir perdonar el cargo',
                'res_model': 'rms.sat.waiver.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_res_model': self._name, 'default_res_id': self.id}}

    def _rms_request_waiver(self, reason):
        self.ensure_one()
        self.action_rms_request_waiver()
        if not (reason or '').strip():
            raise UserError('Indica el motivo de la solicitud.')
        self.sudo().write({'rms_waiver_state': 'requested', 'rms_waiver_reason': reason.strip(),
                           'rms_waiver_approver_id': False, 'rms_waiver_date': False})
        group = self.env.ref('rms_repair_sat.group_sat_waiver_approver')
        for user in group.sudo().all_user_ids.filtered(lambda user: user.active and not user.share):
            self.sudo().activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                                          summary='Autorizar perdonar el cargo de %s' % self.display_name)

    def _rms_decide_waiver(self, approve):
        self.ensure_one()
        if not self.env.user.has_group('rms_repair_sat.group_sat_waiver_approver'):
            raise AccessError('Solo Dirección puede autorizar o rechazar esta solicitud.')
        self.check_access('read')
        record = self.sudo()
        invoice = record._rms_waiver_invoice()
        if record.rms_waiver_state != 'requested':
            raise UserError('No hay una solicitud pendiente.')
        if not invoice or invoice.state != 'draft':
            raise UserError('La factura debe estar en borrador.')
        if approve:
            lines = invoice.invoice_line_ids.filtered(lambda line: not line.display_type or line.display_type == 'product')
            if not lines:
                raise UserError('La factura no tiene líneas de cargo.')
            discount_field = 'discount1' if 'discount1' in lines._fields else 'discount'
            lines.write({discount_field: 100.0})
        record.write({'rms_waiver_state': 'approved' if approve else 'rejected',
                      'rms_waiver_approver_id': self.env.user.id, 'rms_waiver_date': fields.Datetime.now()})
        return True

    def action_rms_approve_waiver(self):
        return self._rms_decide_waiver(True)

    def action_rms_reject_waiver(self):
        return self._rms_decide_waiver(False)


class RepairOrderWaiver(models.Model):
    _name = 'repair.order'
    _inherit = ['repair.order', 'rms.sat.waiver.mixin']

    rms_charge_invoice_id = fields.Many2one('account.move', string='Factura de cargo', copy=False, readonly=True)

    def _rms_waiver_invoice(self):
        self.ensure_one()
        return self.rms_charge_invoice_id

    def action_rms_create_charge_invoice(self):
        self.ensure_one()
        self._rms_check_sat_access('technician')
        if not self.rms_warranty_rejected or (not self.rms_swap_done and self.sale_order_id):
            raise UserError('Este cargo solo corresponde a una garantía rechazada sin pedido de venta o con cambio.')
        if self.rms_charge_invoice_id:
            raise UserError('Ya existe una factura para este cargo.')
        if self.rms_swap_done:
            product = self.rms_swap_lot_id.product_id or self.product_id
            price = product.lst_price
        else:
            product = self.env.ref('rms_repair_sat.product_labour_hour')
            price = self.rms_accepted_amount if self.rms_has_accepted_amount else (
                self.rms_fixed_price_id.price if self.rms_labour_mode == 'fixed' and self.rms_fixed_price_id
                else self.rms_labour_hours * product.lst_price)
            if price <= 0:
                raise UserError('Indica el importe aceptado o la mano de obra antes de facturar.')
        invoice = self.env['account.move'].sudo().create({
            'move_type': 'out_invoice', 'partner_id': self.partner_id.id,
            'invoice_origin': self.name, 'company_id': self.company_id.id,
            'invoice_line_ids': [Command.create({'product_id': product.id, 'name': product.display_name,
                                                  'quantity': 1, 'price_unit': price})],
        })
        self.rms_charge_invoice_id = invoice
        return True


class WarrantySpareWaiver(models.Model):
    _name = 'rms.warranty.spare'
    _inherit = ['rms.warranty.spare', 'rms.sat.waiver.mixin']

    def _rms_waiver_invoice(self):
        self.ensure_one()
        return self.invoice_id
