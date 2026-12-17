from odoo import models, fields, api
from odoo.exceptions import ValidationError

ALLOWED_SERIAL_STATE_CODES = ('second_hand', 'ex_demo')


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    serial_ids = fields.One2many(
        'sale.order.line.serial', 'sale_order_line_id',
        string='Números de Serie',
        help="Números de serie concretos (2ª Mano / Ex-Demo) vendidos en esta línea."
    )
    serial_count = fields.Integer(compute='_compute_serial_count', string='Nº de series')
    serial_state_name = fields.Char(compute='_compute_serial_count', string='Estado de las series')

    @api.depends('serial_ids')
    def _compute_serial_count(self):
        for line in self:
            line.serial_count = len(line.serial_ids)
            line.serial_state_name = line.serial_ids[0].product_state_id.name if line.serial_ids else False

    @api.onchange('serial_ids')
    def _onchange_serial_ids_set_qty(self):
        for line in self:
            if line.serial_ids:
                line.product_uom_qty = len(line.serial_ids)

    @api.constrains('serial_ids', 'product_uom_qty')
    def _check_serial_ids_consistency(self):
        for line in self:
            if not line.serial_ids:
                continue
            states = line.serial_ids.lot_id.product_state_id
            if len(states) > 1:
                raise ValidationError(
                    f"Todos los números de serie de la línea '{line.product_id.display_name}' "
                    "deben estar en el mismo estado (no se pueden mezclar 2ª Mano y Ex-Demo en la misma línea)."
                )
            if line.product_uom_qty != len(line.serial_ids):
                raise ValidationError(
                    f"La cantidad de la línea '{line.product_id.display_name}' ({line.product_uom_qty}) "
                    f"debe coincidir con el número de series seleccionadas ({len(line.serial_ids)})."
                )

    @api.constrains('product_id')
    def _check_serial_product(self):
        self.serial_ids._check_lot_product()

    @api.constrains('product_id')
    def _check_demo_state(self):
        for line in self:
            if line.product_id and line.product_id.product_tmpl_id.product_state_id.code == 'demo':
                raise ValidationError(
                    f"El producto '{line.product_id.name}' está en estado Demo y no puede ser presupuestado ni vendido."
                )

    # ------------------------------------------------------------------
    # Precio y descuento de las líneas con series (2ª Mano / Ex-Demo)
    #
    # Se apoyan en los ganchos estándar de Odoo para que el precio SIGA
    # siendo editable en la línea: el precio de la serie solo se aplica
    # mientras ``price_unit`` coincida con ``technical_price_unit`` (Odoo
    # marca así «precio puesto a mano» y deja de recalcularlo).
    # ------------------------------------------------------------------
    def _rms_serial_state(self):
        """Estado (2ª Mano / Ex-Demo) de las series de la línea, o ``False``."""
        self.ensure_one()
        if not self.serial_ids:
            return self.env['product.state']
        state = self.serial_ids[0].product_state_id
        return state if state.code in ALLOWED_SERIAL_STATE_CODES else self.env['product.state']

    @api.depends('serial_ids', 'serial_ids.price_unit')
    def _compute_price_unit(self):
        return super()._compute_price_unit()

    def _get_display_price_ignore_combo(self):
        """Precio de tarifa; con series, el de cada caja (lote a 0 = tarifa)."""
        price = super()._get_display_price_ignore_combo()
        if self.serial_ids and self._rms_serial_state():
            prices = [serial.price_unit or price for serial in self.serial_ids]
            return sum(prices) / len(prices)
        return price

    @api.depends('serial_ids', 'serial_ids.product_state_id',
                 'serial_ids.product_state_id.default_discount')
    def _compute_discount1(self):
        """El descuento del estado sustituye al de la tarifa (no se acumulan)."""
        super()._compute_discount1()
        for line in self:
            state = line._rms_serial_state()
            if state:
                line.discount1 = state.default_discount
                line.discount2 = line.discount3 = 0.0

    def _sync_serial_state_discount(self):
        """Gancho tras cambiar las series de la línea.

        Recalcula precio (salvo que se haya editado a mano) y descuento.
        Otros módulos (SAT) extienden este método.
        """
        lines = self.sudo()
        lines._compute_price_unit()
        lines._compute_discount1()

    def action_open_serial_selector(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Vender como 2ª Mano / Ex-Demo',
            'res_model': 'sale.order.line.serial.selector.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {'default_sale_order_line_id': self.id},
        }
