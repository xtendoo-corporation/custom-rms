from odoo import models, fields, api
from odoo.exceptions import ValidationError


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    product_state_id = fields.Many2one(
        'product.state',
        string='Estado',
        help="Estado (Nuevo, 2ª Mano, Demo, Ex-Demo...) con el que entra esta "
             "unidad/número de serie. Se copia al número de serie al validar."
    )

    @api.onchange('lot_id')
    def _onchange_lot_id_product_state(self):
        for line in self:
            line.product_state_id = line.lot_id.product_state_id

    @api.model_create_multi
    def create(self, vals_list):
        # Inventory adjustments and internal moves do not run UI onchanges.
        # Only initialise missing values: an explicit reception state wins.
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            if 'product_state_id' not in vals and vals.get('lot_id'):
                vals['product_state_id'] = self.env['stock.lot'].browse(
                    vals['lot_id']
                ).product_state_id.id
        return super().create(vals_list)

    def write(self, vals):
        # Cambiar el nº de serie por programa (escáner, reserva) no pasa por el
        # onchange: sin esto la línea conservaría el estado del nº de serie
        # anterior y _action_done se lo copiaría al nuevo (un 2ª mano quedaría
        # como Nuevo). Un estado explícito en el mismo write manda.
        # Solo sigue al nº de serie nuevo si la línea tenía otro con su estado
        # heredado; en una recepción (sin nº de serie previo, o con estado
        # elegido a mano) se respeta el estado de la línea.
        if 'lot_id' in vals and 'product_state_id' not in vals:
            new_lot = self.env['stock.lot'].browse(vals['lot_id'])
            follow = self.filtered(
                lambda l: l.lot_id and l.lot_id != new_lot
                and l.product_state_id == l.lot_id.product_state_id)
            if follow:
                super(StockMoveLine, follow).write(dict(vals, product_state_id=new_lot.product_state_id.id))
                rest = self - follow
                return super(StockMoveLine, rest).write(vals) if rest else True
        return super().write(vals)

    def _action_done(self):
        # La validación es la venta del depósito: ahí el Demo sí se bloquea, esté o no marcada la línea.
        self.with_context(rms_demo_validating=True)._check_no_demo_in_sale()
        res = super()._action_done()
        for line in self:
            if (line.product_state_id and line.lot_id
                    and line.lot_id.product_state_id != line.product_state_id):
                line.lot_id.product_state_id = line.product_state_id
        return res

    # ------------------------------------------------------------------
    # Demo: no se entrega en una venta (a mano, por reserva ni al validar)
    # ------------------------------------------------------------------
    def _rms_demo_block_kind(self):
        """``'delivery'`` (entrega de venta), ``'deposit_sale'`` (venta de un
        depósito) o ``False`` (la unidad Demo puede moverse: depósito, interno...)."""
        self.ensure_one()
        if self.picking_id and self.picking_id.picking_type_id.code == 'outgoing' and self.move_id.sale_line_id:
            return 'delivery'
        return False

    @api.constrains('lot_id', 'quantity', 'picked', 'move_id')
    def _check_no_demo_in_sale(self):
        for line in self:
            if (line.lot_id.product_state_code == 'ex_demo' and line.state != 'cancel'
                    and line._rms_demo_block_kind() == 'deposit_sale'
                    and (line.picked or self.env.context.get('rms_demo_validating'))
                    and line.lot_id.custom_price <= 0):
                raise ValidationError(
                    f"{line.product_id.display_name} con nº de serie {line.lot_id.name} "
                    "es Ex-Demo y debe tener precio.")
            if line.lot_id.product_state_code != 'demo' or line.state == 'cancel':
                continue
            kind = line._rms_demo_block_kind()
            if kind == 'deposit_sale':
                # Reservar o re-encaminar la entrega del pedido a DEP/VTA no es vender: se avisa al
                # leer/validar (picked) y, en cualquier caso, en _action_done.
                if not line.picked and not self.env.context.get('rms_demo_validating'):
                    continue
                raise ValidationError(
                    f"{line.product_id.display_name} con nº de serie {line.lot_id.name} "
                    "debe pasarse a Ex-Demo y tener precio.")
            if kind:
                raise ValidationError(
                    f"{line.product_id.display_name} con nº de serie {line.lot_id.name} "
                    "está en estado Demo y no se puede entregar en una venta. "
                    "Pásalo a Ex-Demo (con precio) o elige otra unidad.")
