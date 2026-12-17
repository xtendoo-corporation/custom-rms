from collections import defaultdict

from odoo import models, fields, api
from odoo.exceptions import ValidationError

# Estados con precio propio de la serie (obligatorio). Nuevo se vende por serie a precio de tarifa.
PRICED_SERIAL_STATE_CODES = ('second_hand', 'ex_demo')
LIMIT_STOCK_PARAM = 'rms_product_state.limit_discontinued_stock'


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    serial_ids = fields.One2many(
        'sale.order.line.serial', 'sale_order_line_id',
        string='Números de Serie',
        help="Números de serie concretos (Nuevo / 2ª Mano / Ex-Demo) vendidos en esta línea."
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
        """Estado con precio propio (2ª Mano / Ex-Demo) de las series de la línea; vacío si no (Nuevo: tarifa)."""
        self.ensure_one()
        if not self.serial_ids:
            return self.env['product.state']
        state = self.serial_ids[0].product_state_id
        return state if state.code in PRICED_SERIAL_STATE_CODES else self.env['product.state']

    @api.depends('serial_ids', 'serial_ids.price_unit')
    def _compute_price_unit(self):
        return super()._compute_price_unit()

    def _get_display_price_ignore_combo(self):
        """Precio de tarifa; con series, el de cada caja (el del lote, obligatorio)."""
        price = super()._get_display_price_ignore_combo()
        if self.serial_ids and self._rms_serial_state():
            prices = [serial.price_unit for serial in self.serial_ids]
            return sum(prices) / len(prices)
        return price

    # Descuento: el estándar de la tarifa del cliente (product_pricelist_triple_discount) sobre el
    # precio neto de la serie. No hay descuento propio del estado.

    def _sync_serial_state_discount(self):
        """Gancho tras cambiar las series de la línea.

        Recalcula precio (salvo que se haya editado a mano) y descuento (el de la tarifa del cliente).
        Otros módulos (SAT) extienden este método.
        """
        lines = self.sudo()
        lines._compute_price_unit()
        lines._compute_discount1()

    # ------------------------------------------------------------------
    # Descontinuado: solo presupuestable hasta el stock disponible
    # ------------------------------------------------------------------
    @api.model
    def _rms_limit_discontinued_enabled(self):
        value = self.env['ir.config_parameter'].sudo().get_param(LIMIT_STOCK_PARAM, 'False')
        return str(value).lower() in ('1', 'true')

    def _rms_discontinued_available(self, products, order, exclude_lines):
        """Disponible por producto en el almacén de ``order``:
        existencias internas − pendiente de entregar en pedidos borrador/enviado/confirmado.
        """
        warehouse = order.warehouse_id
        stock = {p.id: p.with_context(warehouse_id=warehouse.id, company_id=order.company_id.id,
                                      allowed_company_ids=[order.company_id.id]).qty_available
                 for p in products.sudo()}
        # sudo: las reglas de vendedor ocultarían los presupuestos de otros.
        lines = self.sudo().search([
            ('product_id', 'in', products.ids),
            ('order_id.state', 'in', ('draft', 'sent', 'sale')),
            ('order_id.company_id', '=', order.company_id.id),
            ('order_id.warehouse_id', '=', warehouse.id),
            ('id', 'not in', exclude_lines.ids),
            ('display_type', '=', False),
        ])
        committed = defaultdict(float)
        for line in self._rms_committed_lines(lines):
            committed[line.product_id.id] += max(line.product_uom_qty - line.qty_delivered, 0.0)
        return {pid: stock[pid] - committed.get(pid, 0.0) for pid in stock}

    @api.model
    def _rms_committed_lines(self, lines):
        """Líneas que comprometen stock en el límite de Descatalogado. Gancho: ``rms_sale_reservation``
        deja fuera las de presupuestos cuya reserva ya se liberó."""
        return lines

    def _rms_check_discontinued_stock(self):
        if not self._rms_limit_discontinued_enabled():
            return
        lines = self.filtered(lambda l: l.product_id and not l.display_type
                              and l.order_id.state in ('draft', 'sent', 'sale')
                              and l.product_id.product_tmpl_id.product_state_id.code == 'discontinued')
        by_order = defaultdict(lambda: self.browse())
        for line in lines:
            by_order[line.order_id] |= line
        for order, order_lines in by_order.items():
            available = self._rms_discontinued_available(
                order_lines.product_id, order, order_lines)
            # Varias líneas del mismo producto en el pedido cuentan juntas.
            wanted = defaultdict(float)
            for line in order_lines:
                wanted[line.product_id] += line.product_uom_qty - line.qty_delivered
            for product, qty in wanted.items():
                left = max(available[product.id], 0.0)
                if qty > left:
                    raise ValidationError(
                        f"«{product.display_name}» está descontinuado: quedan {left:g} "
                        f"disponibles (pides {qty:g}).")

    @api.constrains('product_uom_qty', 'product_id')
    def _check_discontinued_stock(self):
        self._rms_check_discontinued_stock()

    def _rms_reservable_state_codes(self):
        """Estados que puede reservar una línea sin serie elegida: solo Nuevo."""
        self.ensure_one()
        return ('new',)

    def _rms_add_pack_serials(self, lots):
        """Añade a la línea las series de un paquete de 2ª Mano (salta el bloqueo de 2ª Mano suelta).

        Punto de entrada para el módulo de paquetes: ``line._rms_add_pack_serials(pack.lot_ids)``."""
        self.ensure_one()
        self.product_uom_qty = len(self.serial_ids.lot_id | lots)
        return self.env['sale.order.line.serial'].with_context(rms_second_hand_from_pack=True).create([
            {'sale_order_line_id': self.id, 'lot_id': lot.id} for lot in lots - self.serial_ids.lot_id])

    def action_open_serial_selector(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Elegir números de serie',
            'res_model': 'sale.order.line.serial.selector.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {'default_sale_order_line_id': self.id},
        }


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        # Red de seguridad: el stock pudo cambiar desde que se guardó la línea.
        self.order_line._rms_check_discontinued_stock()
        return super().action_confirm()

    def rms_line_for_selector(self, index, product_id):
        """Resuelve la línea pulsada en el cliente (clic único del selector).

        Solo tras comprobar que el pedido es legible; devuelve ``False`` si la
        posición no identifica una línea sin ambigüedad.
        """
        self.ensure_one()
        self.check_access('read')
        if type(index) is not int or index < 0 or type(product_id) is not int:
            return False
        lines = self.order_line.filtered(lambda line: not line.display_type and line.product_id)
        if (index >= len(lines) or lines[index].product_id.id != product_id
                or len(lines.filtered(lambda line: line.product_id.id == product_id)) != 1):
            return False
        return lines[index].id
