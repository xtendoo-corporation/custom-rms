from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves.filtered(lambda m: m.state == 'done')._rms_refresh_deposits()
        return moves

    def _rms_refresh_deposits(self):
        """Un movimiento desde/hacia la ubicación de un cliente en depósito (venta, regularización,
        vuelta...) cambia lo que hay en su casa: se recalcula la situación de sus fichas."""
        moves = self.filtered(lambda m: m.location_id._rms_in_customer_deposit()
                              or m.location_dest_id._rms_in_customer_deposit())
        if not moves:
            return
        units = self.env['rms.deposit.unit'].sudo().search([
            ('state', '=', 'out'), ('product_id', 'in', moves.product_id.ids),
            ('company_id', 'in', moves.company_id.ids)])
        cessions = units.cession_id
        if cessions:
            for name in ('rms_deposit_state', 'rms_out_count'):
                self.env.add_to_compute(cessions._fields[name], cessions)


class StockLocation(models.Model):
    _inherit = 'stock.location'

    def _rms_in_customer_deposit(self):
        """¿Cuelga de «Depósitos en clientes» (o es ella)?"""
        self.ensure_one()
        loc = self
        while loc:
            if loc.rms_customer_deposit:
                return True
            loc = loc.location_id
        return False


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    rms_days_out = fields.Integer(string='Días fuera', compute='_compute_rms_days_out')

    def _compute_rms_days_out(self):
        now = fields.Datetime.now()
        for quant in self:
            quant.rms_days_out = max((now - quant.in_date).days, 0) if quant.in_date else 0
