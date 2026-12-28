# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models
from odoo.exceptions import UserError


class RepairBatchAddWizard(models.TransientModel):
    _name = 'rms.repair.batch.add.wizard'
    _description = 'Añadir equipos a una entrada SAT agrupada'

    batch_id = fields.Many2one('rms.repair.batch', required=True, readonly=True)
    mode = fields.Selection([('one', 'Un modelo, varios nº de serie'), ('lines', 'Modelos distintos')],
                            string='Cómo añadir', required=True, default='one')
    product_id = fields.Many2one('product.product', string='Equipo')
    serials = fields.Text(string='Nº de serie', help='Uno por línea: pégalos o léelos con la pistola.')
    quantity = fields.Integer(string='Cantidad', default=1,
                              help='Solo para equipos sin nº de serie: una reparación por unidad.')
    product_tracked = fields.Boolean(compute='_compute_product_tracked')
    line_ids = fields.One2many('rms.repair.batch.add.line', 'wizard_id', string='Equipos')

    @api.depends('product_id')
    def _compute_product_tracked(self):
        for wizard in self:
            wizard.product_tracked = wizard.product_id.tracking != 'none'

    @staticmethod
    def _split_serials(text):
        return [s.strip() for s in re.split(r'[\r\n\t,;]+', text or '') if s.strip()]

    def _pairs(self):
        self.ensure_one()
        if self.mode == 'one':
            if not self.product_id:
                raise UserError('Elige el equipo.')
            if self.product_id.tracking == 'none':
                if self.quantity < 1:
                    raise UserError('Indica cuántas unidades.')
                return [(self.product_id, '')] * self.quantity
            serials = self._split_serials(self.serials)
            if not serials:
                raise UserError('Pega o lee al menos un nº de serie.')
            return [(self.product_id, serial) for serial in serials]
        pairs = []
        for line in self.line_ids:
            if not line.product_id:
                raise UserError('Falta el equipo en alguna línea.')
            serial = (line.serial or '').strip()
            if line.product_id.tracking != 'none' and not serial:
                raise UserError('Falta el nº de serie de %s.' % line.product_id.display_name)
            pairs.append((line.product_id, serial))
        if not pairs:
            raise UserError('Añade al menos una línea.')
        return pairs

    def action_confirm(self):
        self.ensure_one()
        batch = self.batch_id
        if batch.rms_owner_type == 'customer' and not batch.partner_id:
            raise UserError('Indica antes el cliente de la entrada agrupada.')
        pairs = self._pairs()
        Repair = self.env['repair.order']
        Lot = self.env['stock.lot'].sudo()
        seen, repeated, open_elsewhere = set(), [], []
        for repair in batch.repair_ids.filtered(lambda r: r.state != 'cancel'):
            serial = (repair.lot_id.name or repair.rms_serial_in or '').strip()
            if serial:
                seen.add((repair.product_id.id, serial.upper()))
        vals_list = []
        for product, serial in pairs:
            lot = Lot.browse()
            if serial:
                key = (product.id, serial.upper())
                if key in seen:
                    repeated.append('%s · %s' % (product.display_name, serial))
                    continue
                seen.add(key)
                lot = Lot.search([('product_id', '=', product.id), ('name', '=', serial),
                                  ('company_id', 'in', [batch.company_id.id, False])], limit=1)
                domain = [('product_id', '=', product.id), ('rms_stage', 'not in', ('delivered', 'cancel')),
                          ('state', '!=', 'cancel'), ('company_id', '=', batch.company_id.id)]
                domain += [('lot_id', '=', lot.id)] if lot else [('rms_serial_in', '=', serial)]
                existing = Repair.sudo().search(domain, limit=1)
                if existing:
                    open_elsewhere.append('%s · %s (%s)' % (product.display_name, serial, existing.name))
                    continue
            vals_list.append(batch._rms_repair_vals(product, serial, lot))
        problems = []
        if repeated:
            problems.append('Nº de serie repetidos:\n- ' + '\n- '.join(repeated))
        if open_elsewhere:
            problems.append('Ya tienen una reparación abierta:\n- ' + '\n- '.join(open_elsewhere))
        if problems:
            raise UserError('No se ha añadido ningún equipo.\n\n' + '\n\n'.join(problems))
        repairs = Repair.create(vals_list)
        for repair in repairs.filtered('lot_id'):
            repair._onchange_rms_lot_warranty()
        batch.message_post(body='Añadidos %s equipos.' % len(repairs))
        return {'type': 'ir.actions.act_window_close'}


class RepairBatchAddLine(models.TransientModel):
    _name = 'rms.repair.batch.add.line'
    _description = 'Equipo a añadir a la entrada agrupada'

    wizard_id = fields.Many2one('rms.repair.batch.add.wizard', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Equipo', required=True)
    serial = fields.Char(string='Nº de serie')
