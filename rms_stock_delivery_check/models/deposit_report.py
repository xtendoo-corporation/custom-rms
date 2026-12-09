from types import SimpleNamespace

from odoo import api, fields, models

DEFAULT_DEPOSIT_TERMS = (
    "El material relacionado en este documento se entrega en depósito y es y seguirá siendo "
    "propiedad de la empresa. El cliente se compromete a custodiarlo, usarlo con diligencia y "
    "responder de cualquier daño o pérdida que sufra mientras esté en su poder. El cliente "
    "devolverá el material cuando la empresa se lo solicite. La firma de este documento "
    "acredita la recepción del material en el estado indicado."
)


class StockCession(models.Model):
    _inherit = 'stock.cession'

    rms_has_returns = fields.Boolean(compute='_compute_rms_has_returns')

    @api.depends('rms_picking_ids.state')
    def _compute_rms_has_returns(self):
        for cession in self:
            cession.rms_has_returns = bool(cession._rms_done_lines('return'))

    def _rms_deposit_terms(self):
        return self.env['ir.config_parameter'].sudo().get_param(
            'rms_stock_delivery_check.deposit_terms') or DEFAULT_DEPOSIT_TERMS

    def action_rms_print_delivery(self):
        self.ensure_one()
        return self.env.ref('rms_stock_delivery_check.action_report_deposit_delivery').report_action(self)

    def action_rms_print_return(self):
        """Imprime la devolución: una hoja por cada albarán de vuelta validado."""
        self.ensure_one()
        return self.env.ref('rms_stock_delivery_check.action_report_deposit_return').report_action(self)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def action_rms_print_deposit_return(self):
        """Imprime solo la devolución de ESTE albarán de vuelta."""
        self.ensure_one()
        return self.env.ref('rms_stock_delivery_check.action_report_deposit_return').report_action(
            self.rms_cession_id, data={'return_picking_id': self.id})


def _row(product, lot, qty, date_out=None, date_return=None, days=0):
    return SimpleNamespace(product=product, lot=lot, state=lot.product_state_id, qty=qty, date_out=date_out,
                           date_return=date_return, days=days)


def _sort_key(row):
    return (row.product.display_name, row.lot.name or '')


def _out_date(cession, product, lot):
    """Cuándo salió ese equipo: primera salida de este depósito con ese producto/serie."""
    dates = [l.date for l in cession._rms_done_lines('out') if l.product_id == product and l.lot_id == lot]
    if not dates:  # depósito heredado: la fecha de entrada que traía el stock
        dates = [r['date_in'] for r in cession._rms_open_rows()
                 if r['product'] == product and r['lot'] == lot and r['date_in']]
    return min(dates) if dates else False


class ReportDepositDelivery(models.AbstractModel):
    _name = 'report.rms_stock_delivery_check.report_deposit_delivery'
    _description = 'Informe de entrega en depósito'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env['stock.cession'].browse(docids)

        def units_of(cession):  # solo lo realmente entregado: líneas hechas del albarán de salida
            if cession._rms_is_legacy():  # heredado: lo que hay en casa del cliente, con su fecha heredada
                return sorted((_row(r['product'], r['lot'], r['qty'], r['date_in']) for r in cession._rms_open_rows()),
                              key=_sort_key)
            return sorted((_row(l.product_id, l.lot_id, l.quantity, l.date)
                           for l in cession._rms_done_lines('out')), key=_sort_key)

        return {'doc_ids': docids, 'doc_model': 'stock.cession', 'docs': docs, 'units_of': units_of,
                'terms': docs[:1]._rms_deposit_terms() if docs else DEFAULT_DEPOSIT_TERMS}


class ReportDepositReturn(models.AbstractModel):
    _name = 'report.rms_stock_delivery_check.report_deposit_return'
    _description = 'Informe de devolución de depósito'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env['stock.cession'].browse(docids)
        only = (data or {}).get('return_picking_id')

        def returns_of(cession):
            """[(albarán de vuelta, filas devueltas en él)], una hoja por albarán."""
            pickings = cession.rms_picking_ids.filtered(
                lambda p: p.rms_deposit_role == 'return' and p.state == 'done' and (not only or p.id == only))
            result = []
            for picking in pickings.sorted(lambda p: (p.date_done or fields.Datetime.now(), p.id)):
                rows = []
                for line in picking.move_line_ids.filtered(lambda l: l.quantity > 0):
                    out = _out_date(cession, line.product_id, line.lot_id)
                    rows.append(_row(line.product_id, line.lot_id, line.quantity, out, picking.date_done,
                                     max((picking.date_done - out).days, 0) if out else 0))
                result.append((picking, sorted(rows, key=_sort_key)))
            return result

        def still_out_of(cession):
            return sorted((_row(r['product'], r['lot'], r['qty'], _out_date(cession, r['product'], r['lot']), None, r['days'])
                           for r in cession._rms_open_rows()), key=_sort_key)

        return {'doc_ids': docids, 'doc_model': 'stock.cession', 'docs': docs,
                'returns_of': returns_of, 'still_out_of': still_out_of}
