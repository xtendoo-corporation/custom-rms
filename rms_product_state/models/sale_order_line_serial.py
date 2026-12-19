from odoo import models, fields, api
from odoo.exceptions import ValidationError

ALLOWED_SERIAL_STATE_CODES = ('new', 'second_hand', 'ex_demo')
PRICED_CODES = ('second_hand', 'ex_demo')
SECOND_HAND_ONLY_IN_PACK_PARAM = 'rms_product_state.second_hand_only_in_pack'
SECOND_HAND_PACK_MESSAGE = 'Las unidades de 2ª Mano no se presupuestan sueltas: selecciona un paquete de 2ª Mano.'
# Contexto con el que el módulo de paquetes (Álvaro) crea las series de un paquete saltándose el bloqueo.
PACK_CONTEXT_KEY = 'rms_second_hand_from_pack'


class SaleOrderLineSerial(models.Model):
    _name = 'sale.order.line.serial'
    _description = 'Número de serie (Nuevo / 2ª Mano / Ex-Demo) de una línea de venta'
    _rec_name = 'lot_id'

    sale_order_line_id = fields.Many2one(
        'sale.order.line', string='Línea de venta', required=True, ondelete='cascade'
    )
    product_id = fields.Many2one(related='sale_order_line_id.product_id', store=True)
    lot_id = fields.Many2one(
        'stock.lot', string='Nº Serie/Lote', required=True,
        domain="[('product_id', '=', product_id)]"
    )
    product_state_id = fields.Many2one(
        related='lot_id.product_state_id', string='Estado', store=True
    )
    price_unit = fields.Float(
        string='Precio unitario', digits='Product Price',
        help='Precio de esta unidad concreta (el del nº de serie al añadirla). Viene del precio del lote (obligatorio en 2ª Mano / Ex-Demo).'
    )

    _lot_unique_per_line = models.Constraint(
        'UNIQUE(lot_id, sale_order_line_id)',
        'Este número de serie ya está añadido en esta línea.',
    )

    @api.model
    def _rms_second_hand_only_in_pack(self):
        """Interruptor: 2ª Mano solo se presupuesta dentro de un paquete (ausente = desactivado)."""
        value = self.env['ir.config_parameter'].sudo().get_param(SECOND_HAND_ONLY_IN_PACK_PARAM, 'False')
        return str(value).lower() in ('1', 'true')

    @api.model
    def _rms_check_not_loose_second_hand(self, lots):
        """Una serie 2ª Mano no se presupuesta suelta (selector, asistente, create/write).

        PUNTO DE ENTRADA DE LOS PAQUETES: quien cree las series de un paquete de 2ª Mano debe hacerlo con
        ``record.with_context(rms_second_hand_from_pack=True)`` (o ``sale.order.line._rms_add_pack_serials``)
        para saltarse este bloqueo. Ex-Demo y Nuevo no se ven afectados."""
        if self.env.context.get(PACK_CONTEXT_KEY) or not self._rms_second_hand_only_in_pack():
            return
        if lots.filtered(lambda lot: lot.product_state_code == 'second_hand'):
            raise ValidationError(SECOND_HAND_PACK_MESSAGE)

    def _lock_prices(self):
        # Este módulo también funciona sin instalar las restricciones comerciales.
        commercial = self.env.ref('custom.comerciales', raise_if_not_found=False)
        allowed = self.env.ref(
            'rms_ventas_restriccion_comerciales.group_comerciales_quotation_full_edit',
            raise_if_not_found=False,
        )
        return not self.env.su and bool(commercial) and self.env.user.has_group(
            'custom.comerciales'
        ) and not (allowed and self.env.user.has_group(
            'rms_ventas_restriccion_comerciales.group_comerciales_quotation_full_edit'
        ))

    @api.constrains('lot_id', 'sale_order_line_id', 'product_id')
    def _check_lot_product(self):
        for rec in self:
            if rec.lot_id.product_id != rec.sale_order_line_id.product_id:
                raise ValidationError('El lote debe pertenecer al producto de la línea de venta.')

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        new_lots = self.env['stock.lot'].browse([v['lot_id'] for v in vals_list if v.get('lot_id')])
        self._rms_check_not_loose_second_hand(new_lots)
        if not self.env.context.get(PACK_CONTEXT_KEY):
            # En un paquete el precio lo pone el reparto del paquete, no la caja.
            new_lots._rms_check_sale_price()
        for vals in vals_list:
            if self._lock_prices():
                vals.pop('price_unit', None)
            if vals.get('lot_id') and 'price_unit' not in vals:
                lot = self.env['stock.lot'].browse(vals['lot_id'])
                # Nuevo no tiene precio propio: va a precio de tarifa.
                vals['price_unit'] = lot.custom_price if lot.product_state_code in PRICED_CODES else 0.0
        records = super().create(vals_list)
        records._check_state_allowed()
        records._check_new_in_stock()
        records._check_lot_not_sold_elsewhere()
        records.sale_order_line_id._sync_serial_state_discount()
        return records

    def write(self, vals):
        vals = dict(vals)
        if vals.get('lot_id'):
            self._rms_check_not_loose_second_hand(self.env['stock.lot'].browse(vals['lot_id']))
            if not self.env.context.get(PACK_CONTEXT_KEY):
                self.env['stock.lot'].browse(vals['lot_id'])._rms_check_sale_price()
        if self._lock_prices():
            # Cada registro puede tener un lote y un precio custom diferentes.
            for rec in self:
                lot = self.env['stock.lot'].browse(vals.get('lot_id', rec.lot_id.id))
                super(SaleOrderLineSerial, rec).write(dict(
                    vals, price_unit=lot.custom_price if lot.product_state_code in PRICED_CODES else 0.0))
            res = True
        else:
            res = super().write(vals)
        if 'lot_id' in vals:
            self._check_state_allowed()
            self._check_new_in_stock()
            self._check_lot_not_sold_elsewhere()
        self.sale_order_line_id._sync_serial_state_discount()
        return res

    def unlink(self):
        lines = self.sale_order_line_id
        res = super().unlink()
        # Sin series la línea vuelve a la tarifa; con las que queden, se recalcula.
        lines._sync_serial_state_discount()
        return res

    @api.constrains('lot_id', 'sale_order_line_id')
    def _check_discontinued_in_inventory(self):
        """Producto Descontinuado: la serie elegida debe estar en inventario
        (ubicación interna de la empresa del pedido). Mismo interruptor que el
        límite de cantidad; los productos En catálogo no tienen ninguna comprobación."""
        if not self.env['sale.order.line']._rms_limit_discontinued_enabled():
            return
        for rec in self.sudo().filtered(
                lambda r: r.lot_id.product_id.product_tmpl_id.product_state_id.code == 'discontinued'):
            company = rec.sale_order_line_id.order_id.company_id
            quants = self.env['stock.quant']._read_group([
                ('lot_id', '=', rec.lot_id.id),
                ('location_id.usage', '=', 'internal'),
                ('location_id.company_id', '=', company.id),
            ], [], ['quantity:sum'])
            if not quants or (quants[0][0] or 0) <= 0:
                raise ValidationError('Este equipo no está en el inventario: no se puede presupuestar')

    def _check_state_allowed(self):
        for rec in self:
            if rec.lot_id.product_state_id.code not in ALLOWED_SERIAL_STATE_CODES:
                raise ValidationError(
                    f"El número de serie '{rec.lot_id.name}' está en estado "
                    f"'{rec.lot_id.product_state_id.name}'. Solo se pueden vender por número de serie "
                    "unidades en estado Nuevo, 2ª Mano o Ex-Demo."
                )

    @api.model
    def _rms_lots_in_stock(self, lots, company):
        """Subconjunto de ``lots`` con existencias en ubicación interna de ``company``."""
        quants = self.env['stock.quant'].sudo()._read_group([
            ('lot_id', 'in', lots.ids),
            ('location_id.usage', '=', 'internal'),
            ('location_id.company_id', '=', company.id),
        ], ['lot_id'], ['quantity:sum'])
        return self.env['stock.lot'].browse([lot.id for lot, qty in quants if qty > 0])

    def _check_new_in_stock(self):
        """Nuevo condicionado a stock: la serie elegida debe estar en inventario (apartada en un
        único presupuesto: lo garantiza ``_check_lot_not_sold_elsewhere``)."""
        for rec in self.sudo().filtered(lambda r: r.lot_id.product_state_code == 'new'):
            company = rec.sale_order_line_id.order_id.company_id
            if rec.lot_id not in self._rms_lots_in_stock(rec.lot_id, company):
                raise ValidationError(
                    f"El número de serie '{rec.lot_id.name}' (Nuevo) no está en el inventario: "
                    "solo se pueden elegir series Nuevo con existencias.")

    @api.model
    def _rms_holding_domain(self):
        """Dominio (sobre ``sale.order.line.serial``) de las series «ocupadas»: apartadas por un presupuesto o
        pedido vivo. ÚNICA definición de «reserva viva»: la unicidad global, «Apartado en» / «Apartadas»
        de Existencias y el selector la usan. Aquí: todo lo que no esté cancelado.
        ``rms_sale_reservation`` la sobrescribe (caducidad de la reserva, pedidos ya entregados)."""
        return [('sale_order_line_id.order_id.state', '!=', 'cancel')]

    @api.model
    def _rms_reserved_until_label(self, serial):
        """Texto «hasta cuándo» de una serie apartada para el selector (gancho: ``rms_sale_reservation``)."""
        return False

    def _rms_lock_lots(self):
        """Bloqueo de fila de los nº de serie antes de comprobar la unicidad: dos comerciales que cogen la
        misma caja a la vez se serializan (el segundo ve ya el presupuesto del primero)."""
        lot_ids = sorted(set(self.lot_id.ids))
        if lot_ids:
            self.env.cr.execute('SELECT id FROM stock_lot WHERE id IN %s ORDER BY id FOR UPDATE', (tuple(lot_ids),))

    def _rms_holding_message(self, other):
        """Texto del error cuando la serie ya está apartada en ``other`` (series ocupantes)."""
        orders = other.sale_order_line_id.order_id.mapped('name')
        return (f"El número de serie '{other[0].lot_id.name}' ya está asignado en otro presupuesto/pedido "
                f"activo ({', '.join(orders)}).")

    def _check_lot_not_sold_elsewhere(self):
        self._rms_lock_lots()
        for rec in self:
            # sudo: la unicidad es global; las reglas por vendedor ocultarían
            # las asignaciones de otros comerciales.
            other = self.sudo().search([
                ('lot_id', '=', rec.lot_id.id),
                ('id', '!=', rec.id),
            ] + self._rms_holding_domain())
            if other:
                raise ValidationError(self._rms_holding_message(other))
