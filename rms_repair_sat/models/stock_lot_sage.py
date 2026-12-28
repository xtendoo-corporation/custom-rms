# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError

SAGE_SALE_FIELDS = ('rms_sage_sale_date', 'rms_sage_partner_id', 'rms_sage_partner_name',
                    'rms_sage_invoice_ref', 'rms_sage_invoice_date')


class StockLotSageSale(models.Model):
    """Última venta del nº de serie en Sage (lo vendido antes de pasar a Odoo).

    Se carga una vez desde el Excel de Sage; la garantía del SAT toma la fecha
    más reciente entre esta y el último albarán de Odoo al cliente."""
    _inherit = 'stock.lot'

    rms_sage_sale_date = fields.Date(string='Fecha de venta en Sage', copy=False, tracking=True)
    rms_sage_partner_id = fields.Many2one('res.partner', string='Cliente en Sage', copy=False, tracking=True)
    rms_sage_partner_name = fields.Char(string='Cliente en Sage (texto)', copy=False,
                                        help='Nombre del cliente tal como venía en Sage, por si no se encuentra el contacto.')
    rms_sage_invoice_ref = fields.Char(string='Factura de Sage', copy=False, tracking=True)
    rms_sage_invoice_date = fields.Date(string='Fecha de la factura de Sage', copy=False)
    rms_can_edit_sage_sale = fields.Boolean(compute='_compute_rms_can_edit_sage_sale')

    def _compute_rms_can_edit_sage_sale(self):
        allowed = self.env.user.has_group('rms_repair_sat.group_sat_manager')
        for lot in self:
            lot.rms_can_edit_sage_sale = allowed

    def _rms_check_sage_sale_write(self, vals):
        if (any(name in vals for name in SAGE_SALE_FIELDS) and not self.env.su
                and not self.env.user.has_group('rms_repair_sat.group_sat_manager')):
            raise AccessError('Solo el responsable del SAT puede cambiar la venta en Sage del nº de serie.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._rms_check_sage_sale_write(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._rms_check_sage_sale_write(vals)
        return super().write(vals)
