from odoo import api, fields, models


class StockLotStateHistory(models.Model):
    _name = 'stock.lot.state.history'
    _description = 'Historial de cambios de estado de un nº de serie'
    _order = 'date desc, id desc'

    lot_id = fields.Many2one('stock.lot', string='Nº de serie', required=True,
                             ondelete='cascade', index=True)
    product_id = fields.Many2one(related='lot_id.product_id', store=True)
    date = fields.Datetime(string='Fecha', required=True, default=fields.Datetime.now, index=True)
    user_id = fields.Many2one('res.users', string='Usuario', required=True,
                              default=lambda self: self.env.user)
    from_state_id = fields.Many2one('product.state', string='De')
    to_state_id = fields.Many2one('product.state', string='A', required=True)
