from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError


class WarrantySpare(models.Model):
    _name = 'rms.warranty.spare'
    _description = 'Repuesto en garantía'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='Referencia', required=True, default='Nuevo', copy=False, readonly=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    partner_id = fields.Many2one('res.partner', string='Cliente', required=True, tracking=True)
    contact_id = fields.Many2one('res.partner', string='Contacto', domain="[('id', 'child_of', partner_id)]")
    user_id = fields.Many2one('res.users', string='Comercial')
    site = fields.Selection([('madrid', 'Madrid'), ('sevilla', 'Sevilla')], string='Sede', required=True)
    equipment_product_id = fields.Many2one('product.product', string='Equipo del cliente')
    equipment_lot_name = fields.Char(string='Nº de serie del equipo')
    fault = fields.Text(string='Avería indicada')
    spare_product_id = fields.Many2one('product.product', string='Repuesto', required=True,
                                       domain="[('tracking', '!=', 'none')]")
    spare_lot_id = fields.Many2one('stock.lot', string='Nº de serie del repuesto', required=True,
                                   domain="[('product_id', '=', spare_product_id)]")
    return_due_date = fields.Date(string='Fecha límite de devolución', copy=False)
    returned_lot_name = fields.Char(string='Nº de serie de la pieza averiada')
    returned_lot_id = fields.Many2one('stock.lot', string='Pieza averiada', copy=False, readonly=True)
    check_result = fields.Selection([('confirmed', 'Avería confirmada'), ('not_reproduced', 'No se reproduce'),
                                     ('misuse', 'Mal uso (humedad, sobretensión, golpe…)')], string='Resultado')
    check_note = fields.Text(string='Nota de revisión')
    outcome = fields.Selection([('warranty', 'Garantía sigue'), ('charged', 'Se factura')], string='Decisión')
    delivery_picking_id = fields.Many2one('stock.picking', string='Entrega', copy=False, readonly=True)
    return_picking_id = fields.Many2one('stock.picking', string='Devolución', copy=False, readonly=True)
    ra_repair_id = fields.Many2one('repair.order', string='Reparación RA', copy=False, readonly=True)
    invoice_id = fields.Many2one('account.move', string='Factura', copy=False, readonly=True)
    overdue_notified = fields.Boolean(copy=False, readonly=True)
    state = fields.Selection([('draft', 'Borrador'), ('sent', 'Enviado al cliente'),
                              ('returned', 'Pieza averiada recibida'), ('checked', 'Revisada'),
                              ('done', 'Cerrado'), ('cancel', 'Cancelado')], default='draft', required=True,
                             tracking=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code('rms.warranty.spare') or 'Nuevo'
            if 'user_id' not in vals and vals.get('partner_id'):
                vals['user_id'] = self.env['res.partner'].browse(vals['partner_id']).user_id.id
        return super().create(vals_list)

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        self.user_id = self.partner_id.user_id

    @api.constrains('spare_product_id', 'spare_lot_id')
    def _check_spare(self):
        for rec in self:
            if rec.spare_product_id.tracking == 'none':
                raise ValidationError('El repuesto debe tener seguimiento por lote o número de serie.')
            if rec.spare_lot_id.product_id != rec.spare_product_id:
                raise ValidationError('El lote debe pertenecer al repuesto.')

    def _warehouse(self):
        self.ensure_one()
        digit = '1' if self.site == 'madrid' else '7'
        warehouses = self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)])
        warehouse = warehouses.filtered(lambda w: (w.code or '').strip().endswith(digit) and w.rms_ra_location_id)[:1]
        if not warehouse:
            raise UserError('Prepara las ubicaciones SAT de la sede antes de continuar.')
        return warehouse

    def _picking(self, picking_type, source, dest, lot):
        self.ensure_one()
        picking = self.env['stock.picking'].sudo().create({
            'picking_type_id': picking_type.id, 'location_id': source.id, 'location_dest_id': dest.id,
            'partner_id': self.partner_id.id, 'company_id': self.company_id.id, 'origin': self.name,
            # En Odoo 19 stock.move no tiene campo «name».
            'move_ids': [Command.create({
                'product_id': self.spare_product_id.id, 'product_uom': self.spare_product_id.uom_id.id,
                'product_uom_qty': 1, 'location_id': source.id, 'location_dest_id': dest.id,
                'company_id': self.company_id.id})],
        })
        picking.action_confirm()
        move = picking.move_ids
        move.move_line_ids.unlink()
        self.env['stock.move.line'].sudo().create({'move_id': move.id, 'picking_id': picking.id,
            'product_id': self.spare_product_id.id, 'product_uom_id': self.spare_product_id.uom_id.id,
            'quantity': 1, 'lot_id': lot.id, 'location_id': source.id, 'location_dest_id': dest.id,
            'company_id': self.company_id.id})
        move.picked = True
        picking._action_done()
        return picking

    def action_send(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError('Solo se puede enviar un repuesto en borrador.')
            warehouse = rec._warehouse()
            available = self.env['stock.quant']._get_available_quantity(rec.spare_product_id, warehouse.lot_stock_id,
                                                                        lot_id=rec.spare_lot_id, strict=True)
            if available < 1:
                raise UserError('El repuesto no está disponible en el almacén de la sede.')
            customer = rec.partner_id.property_stock_customer
            picking = rec._picking(warehouse.out_type_id, warehouse.lot_stock_id, customer, rec.spare_lot_id)
            try:
                days = max(0, int(self.env['ir.config_parameter'].sudo().get_param('rms_repair_sat.spare_return_days', '30')))
            except (TypeError, ValueError):
                days = 30
            rec.write({'state': 'sent', 'delivery_picking_id': picking.id,
                       'return_due_date': fields.Date.context_today(rec) + timedelta(days=days)})
        return True

    def action_receive(self):
        for rec in self:
            if rec.state != 'sent':
                raise UserError('Solo se puede recibir una pieza de un repuesto enviado.')
            serial = (rec.returned_lot_name or '').strip()
            if not serial:
                raise UserError('Indica el número de serie de la pieza averiada.')
            warehouse = rec._warehouse()
            Lot = self.env['stock.lot'].sudo()
            lot = Lot.search([('name', '=', serial), ('product_id', '=', rec.spare_product_id.id),
                              ('company_id', 'in', [False, rec.company_id.id])], limit=1)
            lot = lot or Lot.create({'name': serial, 'product_id': rec.spare_product_id.id, 'company_id': rec.company_id.id})
            customer = rec.partner_id.property_stock_customer
            quants = self.env['stock.quant'].sudo().search([
                ('product_id', '=', rec.spare_product_id.id), ('lot_id', '=', lot.id),
                ('location_id.usage', 'in', ('customer', 'supplier')), ('quantity', '>', 0)])
            source = customer
            if not quants.filtered(lambda quant: quant.location_id == customer):
                source = quants[:1].location_id or customer
            picking = rec._picking(warehouse.in_type_id, source, warehouse.rms_ra_location_id, lot)
            rec.write({'state': 'returned', 'returned_lot_id': lot.id, 'return_picking_id': picking.id})
        return True

    def action_review(self):
        self.ensure_one()
        if self.state != 'returned':
            raise UserError('Recibe primero la pieza averiada.')
        return {'type': 'ir.actions.act_window', 'name': 'Revisión', 'res_model': 'rms.warranty.spare.check.wizard',
                'view_mode': 'form', 'target': 'new', 'context': {'default_spare_id': self.id}}

    def action_close(self):
        for rec in self:
            if rec.state != 'checked' or not rec.outcome:
                raise UserError('Revisa la pieza y elige una decisión antes de cerrar.')
            if rec.outcome == 'warranty':
                warehouse = rec._warehouse()
                repair = self.env['repair.order'].create({'partner_id': rec.partner_id.id,
                    'product_id': rec.spare_product_id.id, 'lot_id': rec.returned_lot_id.id,
                    'rms_owner_type': 'company', 'rms_site': rec.site, 'rms_fault': rec.fault,
                    'rms_host_product_name': rec.equipment_product_id.name,
                    'rms_host_serial': rec.equipment_lot_name,
                    'product_location_src_id': warehouse.rms_ra_location_id.id,
                    'rms_in_sat': True, 'rms_entry_date': fields.Datetime.now(), 'rms_stage': 'received',
                    'company_id': rec.company_id.id})
                rec.ra_repair_id = repair
            else:
                try:
                    discount = float(self.env['ir.config_parameter'].sudo().get_param('rms_repair_sat.parts_discount', '30'))
                except (TypeError, ValueError):
                    discount = 30
                invoice = self.env['account.move'].sudo().create({'move_type': 'out_invoice', 'partner_id': rec.partner_id.id,
                    'company_id': rec.company_id.id, 'invoice_origin': rec.name,
                    'invoice_line_ids': [Command.create({'product_id': rec.spare_product_id.id,
                        'name': rec.spare_product_id.display_name, 'quantity': 1,
                        'price_unit': rec.spare_product_id.list_price, 'discount': discount})]})
                rec.invoice_id = invoice
                # Si no hay nadie configurado en Administración, la tarea no puede perderse:
                # se asigna a quien cierra el repuesto.
                for user in self.env['repair.order']._rms_admin_users() or self.env.user:
                    rec.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                                          summary='Facturar repuesto %s' % rec.name)
            rec.state = 'done'
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError('Solo se puede cancelar un borrador.')
            rec.state = 'cancel'
        return True

    @api.model
    def _cron_overdue(self):
        today = fields.Date.context_today(self)
        group = self.env.ref('rms_repair_sat.group_sat_manager')
        managers = group.all_user_ids.filtered(lambda u: u.active and not u.share)
        for rec in self.search([('state', '=', 'sent'), ('return_due_date', '<', today), ('overdue_notified', '=', False)]):
            for user in rec.user_id.filtered('active') or managers:
                rec.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                    summary='El cliente no ha devuelto la pieza averiada de %s' % rec.name)
            rec.overdue_notified = True


class WarrantySpareCheckWizard(models.TransientModel):
    _name = 'rms.warranty.spare.check.wizard'
    _description = 'Revisión de repuesto en garantía'

    spare_id = fields.Many2one('rms.warranty.spare', required=True)
    check_result = fields.Selection([('confirmed', 'Avería confirmada'), ('not_reproduced', 'No se reproduce'),
                                     ('misuse', 'Mal uso (humedad, sobretensión, golpe…)')], string='Resultado', required=True)
    check_note = fields.Text(string='Nota de revisión')
    outcome = fields.Selection([('warranty', 'Garantía sigue'), ('charged', 'Se factura')], string='Decisión', required=True)

    @api.onchange('check_result')
    def _onchange_check_result(self):
        self.outcome = 'warranty' if self.check_result == 'confirmed' else 'charged' if self.check_result else False

    def action_confirm(self):
        self.ensure_one()
        if self.spare_id.state != 'returned':
            raise UserError('Recibe primero la pieza averiada.')
        self.spare_id.write({'check_result': self.check_result, 'check_note': self.check_note,
                             'outcome': self.outcome, 'state': 'checked'})
        return {'type': 'ir.actions.act_window_close'}
