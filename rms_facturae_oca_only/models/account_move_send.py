from odoo import api, models


class AccountMoveSend(models.AbstractModel):
    _inherit = 'account.move.send'

    @api.model
    def _is_es_facturae_applicable(self, move) -> bool:
        """El Facturae se genera/firma/envía con el módulo OCA (acción «Create Facturae
        file» y envío FACe automático); la casilla «Factura-e» del núcleo no se ofrece
        para no duplicar el flujo ni generar dos XML distintos de la misma factura."""
        return False
