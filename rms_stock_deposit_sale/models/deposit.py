from odoo import api, fields, models


class StockCession(models.Model):
    """La ficha del depósito queda como documento (hoja firmable, pistola, aviso de días). Lo que hay en casa
    del cliente sale del stock real de su ubicación (stock.quant), no de cerrar unidades a mano."""

    _inherit = 'stock.cession'

    rms_deposit_state = fields.Selection(selection_add=[('closed', 'Cerrado (vendido/regularizado)')])

    def _rms_open_units(self):
        """Lo que sigue en casa del cliente = lo que dice el stock en su ubicación (nº de serie o producto)."""
        self.ensure_one()
        units = self.rms_unit_ids.filtered(lambda u: u.state == 'out').sorted(lambda u: (u.date_out, u.id))
        if not units:
            return {}
        quants = self.env['stock.quant'].sudo().search([
            ('location_id', 'child_of', self.location_dest_id.id), ('quantity', '>', 0),
            ('product_id', 'in', units.product_id.ids), ('company_id', '=', self.company_id.id)])
        pool = {}
        for quant in quants:
            key = (quant.product_id.id, quant.lot_id.id)
            pool[key] = pool.get(key, 0.0) + quant.quantity
        result = {}
        for unit in units:
            key = (unit.product_id.id, unit.lot_id.id)
            taken = max(min(unit.quantity - unit.qty_returned, pool.get(key, 0.0)), 0.0)
            pool[key] = pool.get(key, 0.0) - taken
            result[unit.id] = taken
        return result

    @api.depends('rms_unit_ids.state')
    def _compute_rms_deposit(self):
        super()._compute_rms_deposit()
        for cession in self:
            # salió material, no queda nada en casa del cliente y no todo volvió con vuelta: se vendió o regularizó
            if (cession.rms_deposit_state == 'returned'
                    and cession.rms_unit_ids.filtered(lambda u: u.state == 'out')):
                cession.rms_deposit_state = 'closed'

    def _rms_new_picking(self, role, picking_type, source, dest, quantities):
        """Los albaranes del depósito usan los tipos propios DEP/ENV y DEP/VUE de la sociedad."""
        self.ensure_one()
        warehouse = self._rms_warehouse()
        if warehouse and role in ('out', 'return'):
            picking_type = warehouse._rms_deposit_type(role)
        return super()._rms_new_picking(role, picking_type, source, dest, quantities)
