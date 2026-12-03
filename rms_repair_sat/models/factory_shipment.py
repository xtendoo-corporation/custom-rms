import base64
import io
import os

import openpyxl
import xlsxwriter

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class FactoryShipment(models.Model):
    _name = 'rms.factory.shipment'
    _description = 'Envío a fábrica'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(string='Referencia', required=True, default='Nuevo', copy=False, readonly=True)
    factory_partner_id = fields.Many2one('res.partner', string='Fábrica / fabricante', required=True, tracking=True)
    date = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    tracking_ref = fields.Char(string='Nº de envío')
    ra_number = fields.Char(string='Nº RA (global)', copy=False, tracking=True)
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id, required=True)
    shipping_cost = fields.Monetary(string='Coste del porte', currency_field='currency_id')
    note = fields.Text(string='Nota')
    state = fields.Selection([('draft', 'Borrador'), ('sent', 'Enviado'), ('closed', 'Cerrado')],
                             default='draft', required=True, tracking=True, copy=False)
    line_ids = fields.One2many('repair.order', 'rms_factory_shipment_id', string='Reparaciones', copy=False)
    export_file = fields.Binary(attachment=False, readonly=True)
    export_filename = fields.Char(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code('rms.factory.shipment') or 'Nuevo'
        return super().create(vals_list)

    def action_add_repairs(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_('Solo se pueden añadir reparaciones a un envío en borrador.'))
        return {'type': 'ir.actions.act_window', 'name': 'Añadir reparaciones',
                'res_model': 'rms.factory.shipment.add.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_shipment_id': self.id}}

    def action_send(self):
        for shipment in self:
            if shipment.state != 'draft':
                raise UserError(_('Solo se puede enviar un borrador.'))
            if not shipment.line_ids:
                raise UserError(_('Añade alguna reparación al envío.'))
            missing = shipment.line_ids.filtered(
                lambda r: not ((r.rms_rma_number or '').strip() or (shipment.ra_number or '').strip()))
            if missing:
                raise UserError(_('Falta el RMA en: %s') % ', '.join(missing.mapped('name')))
            shipment.line_ids._rms_validate_shipment_candidates(shipment, linked=True)
            cost = shipment.shipping_cost / len(shipment.line_ids)
            for repair in shipment.line_ids:
                repair._rms_send_to_factory(shipment.factory_partner_id, (repair.rms_rma_number or '').strip() or (shipment.ra_number or '').strip(),
                                            shipment.date, shipment.tracking_ref, cost, shipment.note)
            shipment.state = 'sent'
        return True

    def _rms_export_rows(self):
        self.ensure_one()
        return [(r.rms_rma_number or '', r.product_id.display_name or '', r.product_id.default_code or '',
                 r.lot_id.name or r.rms_serial_in or '', r.partner_id.display_name or '', r.rms_fault or '',
                 r.name or '') for r in self.line_ids]

    def action_export_xlsx(self):
        self.ensure_one()
        stream = io.BytesIO()
        workbook = xlsxwriter.Workbook(stream, {'in_memory': True})
        sheet = workbook.add_worksheet('Envío')
        sheet.write_row(0, 0, ['RMA', 'Modelo', 'Referencia', 'Nº de serie', 'Cliente', 'Avería', 'Reparación'])
        for row, values in enumerate(self._rms_export_rows(), 1):
            for column, value in enumerate(values):
                sheet.write_string(row, column, str(value))
        workbook.close()
        self.write({'export_file': base64.b64encode(stream.getvalue()), 'export_filename': '%s.xlsx' % self.name.replace('/', '-')})
        return {'type': 'ir.actions.act_url', 'url': '/web/content/rms.factory.shipment/%s/export_file/%s?download=true' % (self.id, self.export_filename), 'target': 'self'}

    def action_export_meyer_xlsx(self):
        self.ensure_one()
        missing = self.line_ids.filtered(lambda repair: not repair.rms_meyer_ra_section)
        if missing:
            raise UserError(_('Falta la sección RA Meyer en: %s') % ', '.join(missing.mapped('name')))
        sections = {
            'hf': ('HF DRIVERS', list(range(9, 40)) + list(range(43, 80))),
            'lf': ('LF DRIVERS', list(range(9, 39)) + list(range(42, 79))),
            'module': ('ELEC MODULES', list(range(9, 72))),
            'repair': ('REPAIRS', list(range(9, 36))),
        }
        for section, (sheet_name, rows) in sections.items():
            if len(self.line_ids.filtered(lambda repair: repair.rms_meyer_ra_section == section)) > len(rows):
                raise UserError(_('Demasiadas reparaciones para la hoja %s del formulario Meyer.') % sheet_name)

        template = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'templates', 'meyer_ra_template.xlsx')
        workbook = openpyxl.load_workbook(template)
        for sheet_name, cell in [('HF DRIVERS', 'H2'), ('LF DRIVERS', 'G2'),
                                 ('ELEC MODULES', 'G2'), ('REPAIRS', 'C3')]:
            workbook[sheet_name][cell] = self.ra_number or ''
        for section, (sheet_name, rows) in sections.items():
            sheet = workbook[sheet_name]
            repairs = self.line_ids.filtered(lambda repair: repair.rms_meyer_ra_section == section)
            for repair, row in zip(repairs, rows):
                product = repair.product_id
                fault = ' '.join((repair.rms_fault or '').split())[:120]
                serial = repair.lot_id.name or repair.rms_serial_in or ''
                if section == 'repair':
                    values = [product.name or '', serial, fault]
                else:
                    values = [product.name or '', product.default_code or '', serial,
                              repair.rms_host_product_name or '', repair.rms_host_serial or '',
                              'W' if repair.under_warranty else 'NW']
                    if section == 'hf':
                        values.append('')
                    values.append(fault)
                    if section in ('hf', 'module'):
                        values.append(repair.partner_id.commercial_partner_id.name or '')
                for column, value in enumerate(values, 1):
                    cell = sheet.cell(row=row, column=column, value=value)
                    if isinstance(value, str) and value.startswith('='):
                        cell.data_type = 's'
        stream = io.BytesIO()
        workbook.save(stream)
        filename = 'RA %s Meyer.xlsx' % (self.ra_number or self.name).replace('/', '-')
        attachment = self.env['ir.attachment'].create({
            'name': filename, 'type': 'binary', 'datas': base64.b64encode(stream.getvalue()),
            'res_model': self._name, 'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        self.message_post(body=_('Formulario RA Meyer exportado.'), attachment_ids=attachment.ids)
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % attachment.id, 'target': 'self'}


class RepairOrder(models.Model):
    _inherit = 'repair.order'

    rms_factory_shipment_id = fields.Many2one('rms.factory.shipment', string='Envío a fábrica', copy=False, ondelete='restrict')

    def _rms_is_in_sat_or_ra(self):
        self.ensure_one()
        if not self.rms_in_sat:
            return False
        warehouse = self._rms_sat_locations()
        owner = self.partner_id.id if self.rms_owner_type == 'customer' else False
        return bool(self.env['stock.quant'].sudo().search_count([
            ('product_id', '=', self.product_id.id), ('lot_id', '=', self.lot_id.id),
            ('owner_id', '=', owner), ('location_id', 'in',
             (warehouse.rms_sat_location_id | warehouse.rms_ra_location_id).ids), ('quantity', '>', 0)]))

    def _rms_validate_shipment_candidates(self, shipment, linked=False):
        for repair in self:
            if (not repair._rms_is_in_sat_or_ra() or repair.rms_stage in ('factory', 'delivered', 'cancel')
                    or repair.rms_physically_at_factory
                    or (repair.rms_factory_partner_id and repair.rms_factory_partner_id != shipment.factory_partner_id)
                    or (repair.rms_factory_shipment_id and (not linked or repair.rms_factory_shipment_id != shipment))):
                raise UserError(_('La reparación %s no está disponible para este envío.') % repair.name)
        return True

    def action_rms_add_to_factory_shipment(self):
        return {'type': 'ir.actions.act_window', 'name': 'Añadir a envío a fábrica',
                'res_model': 'rms.factory.shipment.add.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_repair_ids': [(6, 0, self.ids)]}}

    def write(self, vals):
        shipments = self.mapped('rms_factory_shipment_id')
        result = super().write(vals)
        if vals.get('rms_factory_back_date'):
            for shipment in shipments.filtered(lambda s: s.state == 'sent'):
                if shipment.line_ids and all(repair.rms_factory_back_date for repair in shipment.line_ids):
                    shipment.state = 'closed'
        return result
