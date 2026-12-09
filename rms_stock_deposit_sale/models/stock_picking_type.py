from odoo import api, fields, models

KINDS = [
    ('out', 'Envío a depósito'),
    ('return', 'Vuelta de depósito'),
    ('sale', 'Venta desde depósito'),
]
# kind -> (nombre, code, prefijo)
TYPE_DEFS = {
    'out': ('Envío a depósito', 'outgoing', 'DEP/ENV'),
    'return': ('Vuelta de depósito', 'incoming', 'DEP/VUE'),
    'sale': ('Venta desde depósito', 'outgoing', 'DEP/VTA'),
}


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    rms_deposit_kind = fields.Selection(
        KINDS, string='Tipo de depósito', copy=False, index=True,
        help="Marca los tipos de operación propios del depósito de venta (DEP/ENV, DEP/VUE, DEP/VTA).")


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    def _rms_deposit_type(self, kind, create=True):
        """Tipo de operación de depósito de este almacén (se crea la primera vez; idempotente)."""
        self.ensure_one()
        Type = self.env['stock.picking.type'].sudo().with_context(active_test=False)
        ptype = Type.search([('warehouse_id', '=', self.id), ('rms_deposit_kind', '=', kind)], limit=1)
        if ptype or not create:
            return ptype
        name, code, prefix = TYPE_DEFS[kind]
        # por si ya existía a mano con ese prefijo (p. ej. «Venta desde depósito» del ensayo): se adopta
        ptype = Type.search([('warehouse_id', '=', self.id), ('sequence_code', '=', prefix),
                             ('code', '=', code)], limit=1)
        root = self.env['stock.cession']._rms_deposit_location(self.company_id)
        stock, customers = self.lot_stock_id, self.env.ref('stock.stock_location_customers')
        src, dest = {'out': (stock, root), 'return': (root, stock), 'sale': (root, customers)}[kind]
        vals = {
            'name': name, 'rms_deposit_kind': kind, 'default_location_src_id': src.id,
            'default_location_dest_id': dest.id, 'show_operations': False,
            'use_create_lots': False, 'use_existing_lots': True, 'active': True,
        }
        if ptype:
            ptype.write(vals)
            return ptype
        return Type.create(dict(vals, code=code, sequence_code=prefix, warehouse_id=self.id,
                                company_id=self.company_id.id))

    @api.model
    def _rms_deposit_warehouse(self, company):
        """Almacén de la sociedad donde se montan los tipos DEP/* (el principal, el primero)."""
        return self.sudo().search([('company_id', '=', company.id)], order='sequence, id', limit=1)

    def _rms_deposit_setup(self):
        """Ubicación raíz «Depósitos en clientes» + los tres tipos de operación de este almacén."""
        self.ensure_one()
        self.env['stock.cession']._rms_deposit_location(self.company_id)
        return {kind: self._rms_deposit_type(kind) for kind in TYPE_DEFS}
