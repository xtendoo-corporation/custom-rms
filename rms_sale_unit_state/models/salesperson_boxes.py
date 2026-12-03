from odoo import SUPERUSER_ID, api, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .feature_flags import _rms_feature_enabled
from .sale_order_line import _rms_is_discontinued_box


def _rms_salesperson_needs_boxes(env):
    if not _rms_feature_enabled(env, 'salesperson_boxes') or env.su:
        return False
    if env.user.share or not env.user.has_group('sales_team.group_sale_salesman'):
        return False
    try:
        env['stock.lot'].check_access('read')
    except AccessError:
        return True
    return False


def _rms_safe_sudo(records):
    context = {k: records.env.context[k] for k in (
        'lang', 'tz', 'allowed_company_ids', 'rms_syncing_serial_state_discount'
    ) if k in records.env.context}
    # El llamador comprueba antes el acceso del usuario a la línea correspondiente.
    return records.sudo().with_context(context)


def _line(env, line_id, mode='read'):
    if not isinstance(line_id, int) or isinstance(line_id, bool) or not line_id:
        raise AccessError('Se necesita una línea de venta accesible.')
    line = env['sale.order.line'].browse(line_id).exists()
    if not line:
        raise AccessError('Se necesita una línea de venta accesible.')
    line.check_access(mode)
    return line


def _editable(lines):
    for line in lines:
        order = line.order_id
        if order.state not in ('draft', 'sent') or ('locked' in order._fields and order.locked):
            raise UserError('Solo se pueden cambiar las cajas de un presupuesto en borrador o enviado')


def _lots(line, ids):
    if any(not isinstance(i, int) or isinstance(i, bool) or i <= 0 for i in ids):
        raise AccessError('Los números de serie indicados no son válidos.')
    # La línea y el acceso del usuario se han comprobado antes de consultar los lotes.
    lots = _rms_safe_sudo(line.env['stock.lot']).browse(ids).exists()
    if set(lots.ids) != set(ids):
        raise AccessError('Los números de serie indicados no son válidos.')
    for lot in lots:
        if 'active' in lot._fields and not lot.active:
            raise AccessError('Los números de serie indicados no son válidos.')
        state = lot.product_state_id.code
        allowed = state in ('second_hand', 'ex_demo') or (
            _rms_feature_enabled(line.env, 'sell_discontinued') and _rms_is_discontinued_box(lot))
        if lot.product_id.id != line.product_id.id or not allowed or (
                lot.company_id and lot.company_id.id != line.order_id.company_id.id):
            raise AccessError('La caja no pertenece al producto, estado o empresa del presupuesto.')
    return lots


def _commands(line, commands):
    if not isinstance(commands, (list, tuple)):
        raise AccessError('Comandos de cajas no permitidos.')
    clean = []
    for command in commands:
        if not isinstance(command, (list, tuple)) or not command:
            raise AccessError('Comandos de cajas no permitidos.')
        op = command[0]
        if op == 6 and len(command) == 3 and command[1] == 0 and isinstance(command[2], (list, tuple)):
            ids = list(command[2]); _lots(line, ids)
            clean.append((6, 0, ids))
        elif op in (3, 4) and len(command) in (2, 3) and (len(command) == 2 or command[2] == 0):
            _lots(line, [command[1]])
            clean.append((op, command[1], 0))
        elif op == 5 and len(command) in (1, 3) and (len(command) == 1 or tuple(command[1:]) == (0, 0)):
            clean.append((5, 0, 0))
        else:
            raise AccessError('Comandos de cajas no permitidos.')
    return clean


def _rms_box_lock_enabled(env):
    """La exclusión de cajas es una garantía de seguridad siempre activa."""
    return True


def _rms_lock_boxes(env, ids):
    """Exclusión por caja compartida por TODOS los caminos que asignan una caja.

    Odoo trabaja en REPEATABLE READ: esperar un bloqueo no basta, porque al
    despertar la transacción sigue sin ver la reserva confirmada por la otra.
    Por eso además se reescribe la fila del lote (sin cambiar nada): la segunda
    transacción recibe un fallo de serialización, Odoo la reintenta con una
    instantánea nueva y entonces sí ve la reserva.
    """
    ids = sorted(set(ids))
    if ids:
        env.cr.execute('SELECT id FROM stock_lot WHERE id = ANY(%s) ORDER BY id FOR UPDATE', [ids])
        env.cr.execute('UPDATE stock_lot SET id = id WHERE id = ANY(%s)', [ids])


def _lock(env, ids):
    _rms_lock_boxes(env, ids)


class SaleOrderLineSerial(models.Model):
    _inherit = 'sale.order.line.serial'

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().create(vals_list)
        self.check_access('create')
        clean = []
        for vals in vals_list:
            if set(vals) - {'sale_order_line_id', 'lot_id', 'price_unit'} or not vals.get('sale_order_line_id') or not vals.get('lot_id'):
                raise AccessError('Indica únicamente la línea y la caja explícitamente.')
            line = _line(self.env, vals['sale_order_line_id'], 'write')
            _editable(line)
            lot = _lots(line, [vals['lot_id']])
            clean.append({'sale_order_line_id': line.id, 'lot_id': lot.id, 'price_unit': lot.custom_price})
        _lock(self.env, [v['lot_id'] for v in clean])
        # Se han comprobado escritura, estado y pertenencia de cada línea y caja.
        return super(SaleOrderLineSerial, _rms_safe_sudo(self)).create(clean).with_env(self.env)

    def write(self, vals):
        if not _rms_salesperson_needs_boxes(self.env):
            result = super().write(vals)
            # Mover una serie a otra línea (p. ej. desde un pedido cancelado) también es asignar la caja.
            if 'sale_order_line_id' in vals and 'lot_id' not in vals and _rms_box_lock_enabled(self.env):
                self._check_lot_not_sold_elsewhere()
            return result
        self.check_access('write')
        if set(vals) - {'lot_id', 'price_unit'}:
            raise AccessError('Solo se puede cambiar la caja.')
        prepared = []
        for serial in self:
            line = _line(self.env, serial.sale_order_line_id.id, 'write')
            _editable(line)
            lot = _lots(line, [vals['lot_id'] if 'lot_id' in vals else serial.lot_id.id])
            prepared.append((serial, lot))
        if 'lot_id' in vals:
            _lock(self.env, [lot.id for _, lot in prepared])
        for serial, lot in prepared:
            clean = {'price_unit': lot.custom_price}
            if 'lot_id' in vals:
                clean['lot_id'] = lot.id
            # Se han comprobado escritura, estado y pertenencia de la línea y la caja.
            super(SaleOrderLineSerial, _rms_safe_sudo(serial)).write(clean)
        return True

    def unlink(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().unlink()
        self.check_access('unlink')
        lines = self.sale_order_line_id
        lines.check_access('write')
        _editable(lines)
        # Se han comprobado escritura y estado de todas las líneas.
        return super(SaleOrderLineSerial, _rms_safe_sudo(self)).unlink()

    def _check_lot_not_sold_elsewhere(self):
        if not _rms_box_lock_enabled(self.env):
            return super()._check_lot_not_sold_elsewhere()
        # Unicidad global: mismo criterio que el módulo base, pero serializada por caja
        # y sin revelar presupuestos que el usuario no puede leer.
        records = self.sudo()
        records.flush_recordset()
        _rms_lock_boxes(self.env, records.lot_id.ids)
        for rec in records:
            other = records.search([
                ('lot_id', '=', rec.lot_id.id),
                ('id', '!=', rec.id),
                ('sale_order_line_id.order_id.state', '!=', 'cancel'),
            ])
            if not other:
                continue
            orders = other.sale_order_line_id.order_id
            if self.env.uid != SUPERUSER_ID:
                orders = orders.with_env(self.env(su=False))._filtered_access('read')
            detail = f" ({', '.join(orders.mapped('name'))})" if orders else ''
            raise ValidationError(
                f"El número de serie '{rec.lot_id.name}' ya está asignado en otro presupuesto/pedido "
                f"activo{detail}."
            )


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def write(self, vals):
        if vals.get('state') in (None, 'cancel') or not _rms_box_lock_enabled(self.env):
            return super().write(vals)
        # Un pedido cancelado no reserva cajas: al reactivarlo hay que volver a comprobarlas.
        revived = self.filtered(lambda order: order.state == 'cancel')
        result = super().write(vals)
        serials = revived.sudo().order_line.serial_ids
        if serials:
            serials._check_lot_not_sold_elsewhere()
        return result


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.constrains('serial_ids', 'product_uom_qty')
    def _check_serial_ids_consistency(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._check_serial_ids_consistency()
        self.check_access('write')
        # Se ha comprobado escritura sobre todas las líneas.
        super(SaleOrderLine, _rms_safe_sudo(self))._check_serial_ids_consistency()

    @api.constrains('product_id')
    def _check_serial_product(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._check_serial_product()
        self.check_access('write')
        # Se ha comprobado escritura sobre todas las líneas.
        super(SaleOrderLine, _rms_safe_sudo(self))._check_serial_product()

    def _rms_common_serial_state(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super()._rms_common_serial_state()
        self.check_access('read')
        # Se ha comprobado lectura sobre la línea.
        return super(SaleOrderLine, _rms_safe_sudo(self))._rms_common_serial_state()


class SaleOrderLineSerialSelectorWizard(models.TransientModel):
    _inherit = 'sale.order.line.serial.selector.wizard'

    @api.model_create_multi
    def create(self, vals_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().create(vals_list)
        self.check_access('create')
        clean = []
        for vals in vals_list:
            if set(vals) - {'sale_order_line_id', 'state_code', 'lot_ids'}:
                raise AccessError('Campos del selector no permitidos.')
            line = _line(self.env, vals['sale_order_line_id'] if 'sale_order_line_id' in vals
                         else self.env.context.get('default_sale_order_line_id'))
            item = {'sale_order_line_id': line.id}
            if 'state_code' in vals:
                item['state_code'] = vals['state_code']
            if 'lot_ids' in vals:
                item['lot_ids'] = _commands(line, vals['lot_ids'])
            clean.append(item)
        # Se ha comprobado lectura de cada línea y validado cada comando de caja.
        return super(SaleOrderLineSerialSelectorWizard, _rms_safe_sudo(self)).create(clean).with_env(self.env)

    def write(self, vals):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().write(vals)
        self.check_access('write')
        if set(vals) - {'sale_order_line_id', 'state_code', 'lot_ids'}:
            raise AccessError('Campos del selector no permitidos.')
        for wizard in self:
            _line(self.env, wizard.sale_order_line_id.id)
            line = _line(self.env, vals.get('sale_order_line_id', wizard.sale_order_line_id.id))
            if 'sale_order_line_id' in vals:
                # Se ha comprobado lectura de ambas líneas antes de revisar las cajas existentes.
                _lots(line, _rms_safe_sudo(wizard).lot_ids.ids)
            clean = {k: vals[k] for k in ('sale_order_line_id', 'state_code') if k in vals}
            if 'lot_ids' in vals:
                clean['lot_ids'] = _commands(line, vals['lot_ids'])
            # Se ha comprobado lectura de la línea y validado cada comando de caja.
            super(SaleOrderLineSerialSelectorWizard, _rms_safe_sudo(wizard)).write(clean)
        return True

    def web_read(self, specification):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().web_read(specification)
        self.check_access('read')
        self.mapped('sale_order_line_id').check_access('read')
        ordinary = {k: v for k, v in specification.items() if k != 'lot_ids'}
        rows = super().web_read(ordinary)
        if 'lot_ids' in specification:
            # Se ha comprobado lectura del asistente y de sus líneas.
            elevated = _rms_safe_sudo(self)
            by_id = {w.id: w.lot_ids for w in elevated}
            nested = specification['lot_ids'].get('fields')
            for row in rows:
                lots = by_id[row['id']]
                row['lot_ids'] = ([{'id': lot.id, 'display_name': lot.display_name} for lot in lots]
                                  if nested is not None else lots.ids)
        for row in rows:
            if 'lot_candidates' in row:
                row['lot_candidates'] = [{k: v for k, v in item.items() if k in ('id', 'name', 'location', 'reserved_by', 'reserved_in_order')}
                                         for item in (row['lot_candidates'] or [])]
        return rows

    @api.model
    def default_get(self, fields_list):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().default_get(fields_list)
        line_id = self.env.context.get('default_sale_order_line_id')
        result = {}
        if line_id:
            line = _line(self.env, line_id)
            if 'sale_order_line_id' in fields_list:
                result['sale_order_line_id'] = line.id
            # Se ha comprobado lectura de la línea antes de leer sus cajas.
            elevated = _rms_safe_sudo(line)
            if elevated.serial_ids:
                if 'state_code' in fields_list:
                    code = ('discontinued' if all(_rms_is_discontinued_box(s.lot_id) for s in elevated.serial_ids)
                            else elevated.serial_ids[0].product_state_id.code)
                    # Nunca se propone un estado que el selector no ofrece.
                    if code in ('second_hand', 'ex_demo') or (
                            code == 'discontinued' and _rms_feature_enabled(self.env, 'sell_discontinued')):
                        result['state_code'] = code
                if 'lot_ids' in fields_list:
                    result['lot_ids'] = [(6, 0, elevated.serial_ids.lot_id.ids)]
            elif ('state_code' in fields_list and _rms_feature_enabled(self.env, 'sell_discontinued')
                  and elevated.product_id.product_tmpl_id.product_state_id.code == 'discontinued'):
                result['state_code'] = 'discontinued'
        return result

    @api.depends('product_id', 'state_code', 'sale_order_line_id')
    @api.depends_context('uid')
    def _compute_lot_candidates(self):
        if not _rms_salesperson_needs_boxes(self.env):
            super()._compute_lot_candidates()
        else:
            self.mapped('sale_order_line_id').check_access('read')
            # Solo se eleva después de comprobar el acceso a la línea.
            elevated = _rms_safe_sudo(self)
            super(SaleOrderLineSerialSelectorWizard, elevated)._compute_lot_candidates()
            for wizard, elevated_wizard in zip(self, elevated):
                candidates = elevated_wizard.lot_candidates or []
                lots = elevated.env['stock.lot'].browse([item['id'] for item in candidates]).exists()
                permitted = {lot.id for lot in lots if not lot.company_id or lot.company_id == elevated_wizard.sale_order_line_id.order_id.company_id}
                wizard.lot_candidates = [{k: v for k, v in item.items() if k in ('id', 'name', 'location', 'reserved_by')}
                                         for item in candidates if item['id'] in permitted]
        # Las reservas son globales, pero los nombres solo se revelan tras aplicar
        # las reglas de lectura del usuario original, nunca del entorno elevado.
        for wizard in self:
            candidates = wizard.lot_candidates or []
            reserved_ids = [item['id'] for item in candidates if item.get('reserved_by')]
            reservations = self.env['sale.order.line.serial'].sudo().search([
                ('lot_id', 'in', reserved_ids),
                ('sale_order_line_id.order_id.state', '!=', 'cancel'),
                ('sale_order_line_id', '!=', wizard.sale_order_line_id.id),
            ])
            orders = reservations.sale_order_line_id.order_id
            if self.env.uid != SUPERUSER_ID:
                orders = orders.with_env(self.env(su=False))._filtered_access('read')
            readable = set(orders.ids)
            by_lot = {s.lot_id.id: s.sale_order_line_id.order_id for s in reservations
                      if s.sale_order_line_id.order_id.id in readable}
            updated = []
            for item in candidates:
                item = dict(item)
                order = by_lot.get(item['id'])
                if order:
                    item['reserved_by'] = ('en tu presupuesto ' if order.user_id.id == self.env.uid
                                           else 'en el presupuesto ') + order.name
                    item['reserved_in_order'] = True
                updated.append(item)
            wizard.lot_candidates = updated

    def action_confirm(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().action_confirm()
        self.ensure_one()
        self.check_access('write')
        line = _line(self.env, self.sale_order_line_id.id, 'write')
        _editable(line)
        # Se ha comprobado escritura y estado de la línea antes de leer sus cajas.
        lot_ids = _rms_safe_sudo(self).lot_ids.ids
        _lots(line, lot_ids)
        if not lot_ids:
            raise UserError('Selecciona al menos un número de serie.')
        line.serial_ids.unlink()
        line.product_uom_qty = len(lot_ids)
        self.env['sale.order.line.serial'].create([{'sale_order_line_id': line.id, 'lot_id': lot_id} for lot_id in lot_ids])
        return {'type': 'ir.actions.act_window_close'}

    def action_clear(self):
        if not _rms_salesperson_needs_boxes(self.env):
            return super().action_clear()
        self.ensure_one()
        self.check_access('write')
        line = _line(self.env, self.sale_order_line_id.id, 'write')
        _editable(line)
        line.serial_ids.unlink()
        return {'type': 'ir.actions.act_window_close'}
