from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

from .tools import clean_code


class RmsDepositSerialWizard(models.TransientModel):
    """Diálogo para la vuelta (DEP/VUE) o la venta (DEP/VTA) desde depósito: los nº de serie que el cliente tiene
    con casilla, ya marcados. «Leer con pistola» abre el checklist sin más."""

    _name = 'rms.deposit.serial.wizard'
    _description = 'Nº de serie en casa del cliente (diálogo)'

    picking_id = fields.Many2one('stock.picking', string='Albarán', required=True, readonly=True, ondelete='cascade')
    partner_id = fields.Many2one(related='picking_id.partner_id', string='Cliente')
    is_return = fields.Boolean(compute='_compute_is_return')
    line_ids = fields.One2many('rms.deposit.serial.pick', 'wizard_id', string='Nº de serie')

    @api.depends('picking_id.rms_deposit_role')
    def _compute_is_return(self):
        for wizard in self:
            wizard.is_return = wizard.picking_id.rms_deposit_role == 'return'

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new'}

    def action_select_all(self):
        self.line_ids.filtered(lambda r: not r.already_read).selected = True
        return self._reopen()

    def action_select_none(self):
        self.line_ids.selected = False
        return self._reopen()

    def action_confirm(self):
        self.ensure_one()
        return self.line_ids.filtered('selected').action_add_to_picking()

    def action_scan(self):
        """Leer con pistola: abre el checklist tal cual."""
        self.ensure_one()
        return self.picking_id.action_open_delivery_check()


class RmsDepositSerialPick(models.TransientModel):
    """Una fila por nº de serie que el cliente tiene en depósito, para marcarlos con casillas y pasarlos
    de golpe al checklist de la vuelta (DEP/VUE) o de la entrega de venta (DEP/VTA). No guarda nada
    propio: cada marca se convierte en una lectura normal del checklist (mismas comprobaciones que con la
    pistola, mismo registro), así que el escaneo y el tecleo siguen igual."""

    _name = 'rms.deposit.serial.pick'
    _description = 'Nº de serie en casa del cliente (selección)'
    _order = 'product_id, date_out, lot_id'

    wizard_id = fields.Many2one('rms.deposit.serial.wizard', string='Asistente', ondelete='cascade', index=True)
    resolve_id = fields.Many2one('rms.order.deposit.resolve', string='Resolver desde el pedido', ondelete='cascade',
                                 index=True)
    cession_id = fields.Many2one('stock.cession', string='Depósito', ondelete='cascade')
    picking_id = fields.Many2one('stock.picking', string='Albarán', ondelete='cascade', index=True)
    selected = fields.Boolean(string='Marcar')
    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='Nº de serie', readonly=True)
    date_out = fields.Datetime(string='Salió el', readonly=True)
    days_out = fields.Integer(string='Días fuera', readonly=True)
    already_read = fields.Boolean(string='Ya leído', readonly=True,
                                  help="Ya está leído en el checklist de este albarán.")

    def action_add_to_picking(self):
        """Pasa los marcados al checklist. Lo que ya está leído se salta; si el albarán es una venta y se
        marcan más de las que pide, entran las más antiguas y el resto se avisa."""
        rows = self.filtered(lambda r: not r.already_read)
        pickings = rows.picking_id
        if len(pickings) != 1:
            raise UserError(_("Marca equipos de un solo albarán."))
        picking = pickings
        picking._rms_check_can_operate()
        if not rows:
            raise UserError(_("Marca al menos un nº de serie que no esté ya leído."))
        remaining = picking._rms_remaining_by_product()
        added = skipped = problems = 0
        for row in rows.sorted(lambda r: (r.date_out or fields.Datetime.now(), r.id)):
            if remaining.get(row.product_id.id, 0) < 1:
                skipped += 1
                continue
            result = picking.rms_check_scan(clean_code(row.lot_id.name) or row.lot_id.name)
            scan = result.get('scan') or {}
            if scan.get('result') in ('ok', 'amber'):
                remaining[row.product_id.id] -= 1
                added += 1
            else:
                problems += 1
        parts = [_("%s añadidos al checklist.", added)]
        if skipped:
            parts.append(_("%s no entran: el albarán no pide más unidades de ese producto.", skipped))
        if problems:
            parts.append(_("%s con aviso en rojo: míralos en el checklist.", problems))
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': _("Nº de serie del cliente"), 'message': ' '.join(parts),
            'type': 'warning' if (skipped or problems) else 'success', 'sticky': bool(skipped or problems),
            'next': picking.action_open_delivery_check()}}


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    rms_can_pick_serials = fields.Boolean(
        string='Se pueden elegir series del cliente', compute='_compute_rms_can_pick_serials')

    @api.depends('rms_deposit_role', 'picking_type_id.rms_deposit_kind', 'state', 'rms_check_state')
    def _compute_rms_can_pick_serials(self):
        for picking in self:
            picking.rms_can_pick_serials = bool(
                (picking.rms_deposit_role == 'return' or picking.picking_type_id.rms_deposit_kind == 'sale')
                and picking.state not in ('draft', 'done', 'cancel')
                and picking.rms_check_state in ('none', 'in_progress'))

    def _rms_remaining_by_product(self):
        """{producto: unidades con nº de serie que aún faltan por leer}."""
        self.ensure_one()
        scans = self.rms_check_scan_ids.filtered(lambda s: s._occupies())
        remaining = {}
        for move in self._rms_check_moves().filtered(self._rms_is_serial):
            read = len(scans.filtered(lambda s: s.move_id == move))
            remaining[move.product_id.id] = remaining.get(move.product_id.id, 0) + max(
                self._rms_demand(move) - read, 0)
        return remaining

    def _rms_customer_serial_rows(self):
        """[(producto, serie, desde cuándo, días)] de los nº de serie que el cliente tiene en depósito y que
        este albarán puede recoger (vuelta: los de ese depósito; venta: los de la ubicación del cliente)."""
        self.ensure_one()
        products = self._rms_check_moves().filtered(self._rms_is_serial).product_id
        rows = []
        if self.rms_deposit_role == 'return' and self.rms_cession_id:
            for row in self.rms_cession_id._rms_open_rows():
                if row['lot'] and row['product'] in products:
                    rows.append((row['product'], row['lot'], row['date_in'], row['days']))
        else:
            quants = self.env['stock.quant'].sudo().search([
                ('location_id', 'child_of', self.location_id.id), ('quantity', '>', 0),
                ('lot_id', '!=', False), ('product_id', 'in', products.ids)])
            for quant in quants:
                rows.append((quant.product_id, quant.lot_id, quant.rms_date_in, quant.rms_days_out))
        return rows

    def action_rms_pick_serials(self):
        """Abre el listado de los nº de serie del cliente con casillas, buscador y «marcar todos»."""
        self.ensure_one()
        if not self.rms_can_pick_serials:
            raise UserError(_("Este albarán no es una vuelta ni una venta desde depósito, o ya no admite lecturas."))
        read = self.rms_check_scan_ids.filtered(lambda s: s._occupies()).lot_id
        rows = self._rms_customer_serial_rows()
        if not rows:
            raise UserError(_("El cliente no tiene en depósito nº de serie de los productos de este albarán."))
        # marcados de entrada: los más antiguos hasta lo que aún pide el albarán
        remaining = self._rms_remaining_by_product()
        lines = []
        for product, lot, date_out, days in sorted(rows, key=lambda r: (r[2] or fields.Datetime.now(), r[1].id)):
            take = lot not in read and remaining.get(product.id, 0) >= 1
            if take:
                remaining[product.id] -= 1
            lines.append(Command.create({
                'picking_id': self.id, 'product_id': product.id, 'lot_id': lot.id, 'date_out': date_out or False,
                'days_out': days, 'already_read': lot in read, 'selected': take}))
        wizard = self.env['rms.deposit.serial.wizard'].create({'picking_id': self.id, 'line_ids': lines})
        return {
            'type': 'ir.actions.act_window',
            'name': _("Vuelve al almacén") if self.rms_deposit_role == 'return' else _("El cliente lo compra"),
            'res_model': 'rms.deposit.serial.wizard', 'res_id': wizard.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
        }
