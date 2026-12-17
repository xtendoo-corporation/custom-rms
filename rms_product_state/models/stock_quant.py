from odoo import api, fields, models


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    product_state_id = fields.Many2one(
        related='lot_id.product_state_id',
        string='Estado',
        store=True,
        readonly=False,
        help="Estado del número de serie/lote. Editable desde aquí: se "
             "actualiza directamente en el número de serie."
    )
    rms_reserved_order_id = fields.Many2one(
        'sale.order', string='Apartado en', compute='_compute_rms_reserved',
        search='_search_rms_reserved_order',
        help="Presupuesto o pedido activo que tiene esta serie apartada.",
    )
    rms_reserved_user_id = fields.Many2one(
        'res.users', string='Comercial', compute='_compute_rms_reserved',
    )

    @api.model
    def _rms_reserved_serials(self, lots):
        """{lot_id: sale.order} en una sola consulta (sudo: ve presupuestos ajenos)."""
        serials = self.env['sale.order.line.serial'].sudo().search([
            ('lot_id', 'in', lots.ids),
            ('sale_order_line_id.order_id.state', '!=', 'cancel'),
        ])
        return {s.lot_id.id: s.sale_order_line_id.order_id for s in serials}

    @api.depends('lot_id')
    def _compute_rms_reserved(self):
        reserved = self._rms_reserved_serials(self.lot_id) if self.lot_id else {}
        for quant in self:
            order = reserved.get(quant.lot_id.id)
            quant.rms_reserved_order_id = order.id if order else False
            quant.rms_reserved_user_id = order.user_id.id if order else False

    def _search_rms_reserved_order(self, operator, value):
        domain = [('sale_order_line_id.order_id.state', '!=', 'cancel')]
        values = [value] if isinstance(value, (bool, int, str)) or not value else list(value)
        if not any(values):
            # «Apartadas» = ('rms_reserved_order_id', '!=', False); libres, el inverso.
            positive = operator in ('!=', 'not in')
        else:
            positive = True
            domain.append(('sale_order_line_id.order_id', operator, value))
        lots = self.env['sale.order.line.serial'].sudo().search(domain).lot_id
        return [('lot_id', 'in' if positive else 'not in', lots.ids)]

    @api.model
    def _gather(self, product_id, location_id, lot_id=None, package_id=None, owner_id=None,
                strict=False, qty=0):
        quants = super()._gather(product_id, location_id, lot_id=lot_id, package_id=package_id,
                                 owner_id=owner_id, strict=strict, qty=qty)
        codes = self.env.context.get('rms_reserve_state_codes')
        if codes and not lot_id:
            quants = quants.filtered(lambda q: not q.lot_id or q.lot_id.product_state_id.code in codes)
        return quants
