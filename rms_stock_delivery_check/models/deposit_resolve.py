from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError

from .tools import clean_code

RETURNABLE_STATES = ('out', 'partial')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    rms_deposit_units = fields.Integer(string='Equipos en depósito', compute='_compute_rms_deposit_info')
    rms_deposit_since = fields.Date(string='En depósito desde', compute='_compute_rms_deposit_info')

    @api.depends('rms_cession_ids.rms_deposit_state', 'rms_cession_ids.rms_out_count',
                 'rms_cession_ids.rms_days_out')
    def _compute_rms_deposit_info(self):
        today = fields.Date.context_today(self)
        for order in self:
            open_c = order.sudo().rms_cession_ids.filtered(lambda c: c.rms_deposit_state in RETURNABLE_STATES)
            order.rms_deposit_units = int(sum(open_c.mapped('rms_out_count')))
            days = max(open_c.mapped('rms_days_out'), default=0)
            order.rms_deposit_since = today - timedelta(days=days) if open_c else False

    # ------------------------------------------------------------ «El cliente lo compra» / «Vuelve al almacén»
    def action_rms_deposit_buy(self):
        return self._rms_resolve_action('buy')

    def action_rms_deposit_return(self):
        return self._rms_resolve_action('return')

    def _rms_resolve_action(self, mode):
        """Diálogo con las series que el cliente tiene en depósito de este pedido, marcadas de entrada."""
        self.ensure_one()
        if self.state != 'sale':
            raise UserError(_("Solo se puede resolver un depósito de un pedido confirmado."))
        lines = []
        if mode == 'buy':
            pickings = self._rms_deposit_moves().picking_id.sudo()
            if not pickings:
                raise UserError(_("No hay nada del depósito pendiente de entregar en este pedido."))
            # solo las series de los depósitos de ESTE pedido (el cliente puede tener más material en su ubicación)
            mine = self.env['stock.lot'].concat(*[row[2] for rows in self._rms_open_lots().values() for row in rows])
            for picking in pickings:
                read = picking.rms_check_scan_ids.filtered(lambda s: s._occupies()).lot_id
                remaining = picking._rms_remaining_by_product()
                rows = sorted((r for r in picking._rms_customer_serial_rows() if r[1] in mine),
                              key=lambda r: (r[2] or fields.Datetime.now(), r[1].id))
                for product, lot, date_out, days in rows:
                    take = lot in read
                    if not take and remaining.get(product.id, 0) >= 1:
                        take = True
                        remaining[product.id] -= 1
                    lines.append(Command.create({
                        'picking_id': picking.id, 'product_id': product.id, 'lot_id': lot.id,
                        'date_out': date_out or False, 'days_out': days, 'selected': take}))
        else:
            for cession in self.sudo().rms_cession_ids.filtered(lambda c: c.rms_deposit_state in RETURNABLE_STATES):
                for row in sorted(cession._rms_open_rows(), key=lambda r: (r['date_in'] or fields.Datetime.now())):
                    if row['lot']:
                        lines.append(Command.create({
                            'cession_id': cession.id, 'product_id': row['product'].id, 'lot_id': row['lot'].id,
                            'date_out': row['date_in'] or False, 'days_out': row['days'], 'selected': True}))
        if not lines:
            raise UserError(_("El cliente no tiene en depósito nº de serie de este pedido."))
        wizard = self.env['rms.order.deposit.resolve'].create({'order_id': self.id, 'mode': mode, 'line_ids': lines})
        return {
            'type': 'ir.actions.act_window',
            'name': _("El cliente lo compra") if mode == 'buy' else _("Vuelve al almacén"),
            'res_model': 'rms.order.deposit.resolve', 'res_id': wizard.id, 'view_mode': 'form',
            'views': [(False, 'form')], 'target': 'new',
        }


class RmsOrderDepositResolve(models.TransientModel):
    """Diálogo del pedido: qué series compra el cliente o cuáles vuelven. Por debajo se siguen creando y
    validando la DEP/VTA y la DEP/VUE con sus lecturas (trazabilidad y SII intactos)."""

    _name = 'rms.order.deposit.resolve'
    _description = 'Resolver un depósito desde el pedido (compra o vuelta)'

    order_id = fields.Many2one('sale.order', string='Pedido', required=True, readonly=True, ondelete='cascade')
    partner_id = fields.Many2one(related='order_id.partner_id', string='Cliente')
    mode = fields.Selection([('buy', 'Compra'), ('return', 'Vuelta')], required=True, readonly=True)
    line_ids = fields.One2many('rms.deposit.serial.pick', 'resolve_id', string='Nº de serie')

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new'}

    def action_select_all(self):
        self.line_ids.selected = True
        return self._reopen()

    def action_select_none(self):
        self.line_ids.selected = False
        return self._reopen()

    # -------------------------------------------------------------- utilidades
    @api.model
    def _return_picking(self, cession):
        cession = cession.sudo()
        domain = lambda p: p.rms_deposit_role == 'return' and p.state not in ('done', 'cancel')  # noqa: E731
        picking = cession.rms_picking_ids.filtered(domain)[:1]
        if not picking:
            cession.action_rms_register_return()
            picking = cession.rms_picking_ids.filtered(domain)[:1]
        return picking.sudo()

    @api.model
    def _apply(self, picking, wanted, exact):
        """Deja en el albarán exactamente (exact) o al menos (no exact) esas series leídas y, si todas salen en verde,
        lo valida. Devuelve True si se validó; False si hay que abrir el checklist (ámbar, rojo, revisión, o
        ya pendiente de un administrador)."""
        picking = picking.sudo()
        if picking.rms_check_state == 'pending_admin':
            return False
        if picking.rms_check_state == 'ready':
            picking.rms_check_reopen()
        active = picking.rms_check_scan_ids.filtered(lambda s: not s.undone)
        if exact:
            for scan in active.filtered(lambda s: s.lot_id and s.lot_id not in wanted and s._occupies()):
                picking.rms_check_undo(scan.id)
        read = picking.rms_check_scan_ids.filtered(lambda s: s._occupies()).lot_id
        for lot in wanted - read:
            picking.rms_check_scan(clean_code(lot.name) or lot.name)
        scans = picking.rms_check_scan_ids.filtered(lambda s: not s.undone and s.lot_id in wanted)
        if len(scans) != len(wanted) or any(s.result != 'ok' or s.needs_review for s in scans):
            return False
        return picking.rms_check_finish_and_validate()['status'] == 'done'

    # -------------------------------------------------------------- confirmar
    def action_confirm(self):
        self.ensure_one()
        selected = self.line_ids.filtered('selected')
        review = self.env['stock.picking']
        validated = 0
        if self.mode == 'buy':
            if not selected:
                raise UserError(_(
                    "Marca al menos un nº de serie que compra el cliente. Si no compra nada, usa «Vuelve al almacén»."))
            for picking in self.line_ids.picking_id:
                wanted = selected.filtered(lambda l: l.picking_id == picking).lot_id
                if not wanted:
                    continue
                if self._apply(picking, wanted, exact=True):
                    validated += len(wanted)
                else:
                    review |= picking.sudo()
        else:
            if not selected:
                raise UserError(_("Marca al menos un nº de serie que vuelve."))
            for cession in selected.cession_id:
                picking = self._return_picking(cession)
                wanted = selected.filtered(lambda l: l.cession_id == cession).lot_id
                if self._apply(picking, wanted, exact=False):
                    validated += len(wanted)
                else:
                    review |= picking
        if review:
            return review[0].action_open_delivery_check()
        message = (_("%(n)s equipo(s) vendido(s) a %(partner)s: el pedido queda para facturar.",
                     n=validated, partner=self.order_id.partner_id.display_name) if self.mode == 'buy'
                   else _("%(n)s equipo(s) de vuelta en el almacén.", n=validated))
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': _("Compra registrada") if self.mode == 'buy' else _("Vuelta registrada"),
            'message': message, 'type': 'success',
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}}}

    def action_scan(self):
        """Leer con pistola: abre el checklist del albarán correspondiente."""
        self.ensure_one()
        if self.mode == 'buy':
            picking = self.line_ids.picking_id[:1]
        else:
            picking = self._return_picking(self.line_ids.cession_id[:1])
        return picking.action_open_delivery_check()
