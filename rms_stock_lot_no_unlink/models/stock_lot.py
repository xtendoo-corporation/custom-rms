from odoo import _, models
from odoo.exceptions import AccessError


class StockLot(models.Model):
    _inherit = 'stock.lot'

    def unlink(self):
        if not self.env.su and not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_(
                'No puede borrar lotes/números de serie. Pida a un responsable de '
                'Inventario que lo haga (puede crearlos y modificarlos).'))
        return super().unlink()
