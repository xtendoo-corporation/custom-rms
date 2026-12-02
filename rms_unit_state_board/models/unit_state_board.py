from odoo import fields, models, tools


class UnitStateBoard(models.Model):
    _name = 'rms.unit.state.board'
    _description = 'Equipos por estado'
    _auto = False
    _order = 'product_name, serial, id'
    _rec_name = 'product_name'

    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    default_code = fields.Char(string='Referencia', readonly=True)
    product_name = fields.Char(string='Producto', readonly=True)
    product_label = fields.Char(string='Producto', readonly=True)
    brand_id = fields.Many2one('product.category', string='Marca', readonly=True)
    serial = fields.Char(string='Nº de serie', readonly=True)
    lot_id = fields.Many2one('stock.lot', string='Lote', readonly=True)
    warehouse_id = fields.Many2one('stock.warehouse', string='Nave', readonly=True)
    warehouse_name = fields.Char(string='Nave', readonly=True)
    company_id = fields.Many2one('res.company', string='Compañía', readonly=True)
    board_state = fields.Selection([
        ('ex_demo', 'Ex-Demo'), ('second_hand', '2ª Mano'),
        ('discontinued', 'Descontinuado'), ('demo', 'Demo (no se vende)'),
    ], string='Estado', readonly=True)
    unit_price = fields.Monetary(string='Precio de la caja', currency_field='currency_id', readonly=True)
    list_price = fields.Monetary(string='Precio nuevo', currency_field='currency_id', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Moneda', readonly=True)
    situation = fields.Selection([
        ('free', 'Libre'), ('reserved', 'Apartada'), ('not_for_sale', 'No se vende'),
    ], string='Situación', readonly=True)
    reserved_user_id = fields.Many2one('res.users', string='Apartada por', readonly=True)
    reserved_order_id = fields.Many2one('sale.order', string='Presupuesto', readonly=True)
    reserved_until = fields.Date(string='Hasta', readonly=True)
    source = fields.Selection([
        ('stock', 'En stock'), ('count', 'Leído en recuento, sin cargar'),
    ], string='Origen', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(r"""
            CREATE VIEW rms_unit_state_board AS (
                WITH lots AS (
                    SELECT l.*, CASE WHEN regexp_replace(l.name, '[\s\-./_]+', '', 'g') = '' THEN ''
                        ELSE COALESCE(NULLIF(ltrim(upper(regexp_replace(
                            l.name, '[\s\-./_]+', '', 'g')), '0'), ''), '0') END AS serial_key
                    FROM stock_lot l
                    WHERE NULLIF(trim(l.name), '') IS NOT NULL
                ), stock_balances AS (
                    SELECT q.lot_id, q.company_id, sum(q.quantity) AS quantity
                    FROM stock_quant q
                    JOIN stock_location loc ON loc.id = q.location_id AND loc.usage = 'internal'
                    WHERE q.lot_id IS NOT NULL
                    GROUP BY q.lot_id, q.company_id
                    HAVING sum(q.quantity) > 0
                ), warehouse_balances AS (
                    SELECT q.lot_id, q.company_id, loc.warehouse_id, sum(q.quantity) AS quantity
                    FROM stock_quant q
                    JOIN stock_location loc ON loc.id = q.location_id AND loc.usage = 'internal'
                    WHERE q.lot_id IS NOT NULL AND loc.warehouse_id IS NOT NULL
                    GROUP BY q.lot_id, q.company_id, loc.warehouse_id
                    HAVING sum(q.quantity) > 0
                ), stock_warehouses AS (
                    SELECT DISTINCT ON (lot_id, company_id) lot_id, company_id, warehouse_id
                    FROM warehouse_balances
                    ORDER BY lot_id, company_id, quantity DESC, warehouse_id NULLS LAST
                ), stock_units AS (
                    SELECT l.id::bigint * 1000 + balance.company_id AS id,
                        l.product_id, l.name AS serial, l.serial_key,
                        l.id AS lot_id, warehouse.warehouse_id, balance.company_id,
                        l.product_state_id, 'stock'::text AS source
                    FROM lots l
                    JOIN stock_balances balance ON balance.lot_id = l.id
                    LEFT JOIN stock_warehouses warehouse ON warehouse.lot_id = l.id
                        AND warehouse.company_id = balance.company_id
                ), latest_scans AS (
                    SELECT DISTINCT ON (s.product_id, s.serial_normalized, sess.company_id)
                        s.id, s.product_id, COALESCE(NULLIF(s.lot_name, ''), s.code) AS serial,
                        s.serial_normalized AS serial_key, sess.location_id, sess.company_id,
                        s.product_state_id
                    FROM rms_stock_count_scan s
                    JOIN rms_stock_count_session sess ON sess.id = s.session_id
                    WHERE s.product_id IS NOT NULL AND COALESCE(s.serial_normalized, '') <> ''
                      AND NOT COALESCE(s.ignored, false) AND s.scan_type <> 'ignored'
                      AND sess.state NOT IN ('cancel', 'done')
                    ORDER BY s.product_id, s.serial_normalized, sess.company_id, s.scanned_at DESC, s.id DESC
                ), count_units AS (
                    SELECT DISTINCT ON (s.id) s.*, l.id AS lot_id
                    FROM latest_scans s
                    LEFT JOIN lots l ON l.product_id = s.product_id
                        AND l.serial_key = s.serial_key
                        AND (l.company_id IS NULL OR l.company_id = s.company_id)
                    ORDER BY s.id, (l.name = s.serial) DESC NULLS LAST, l.id
                ), units AS (
                    SELECT id, product_id, serial, serial_key, lot_id, warehouse_id,
                           company_id, product_state_id, source FROM stock_units
                    UNION ALL
                    SELECT -s.id, s.product_id, s.serial, s.serial_key, s.lot_id,
                           loc.warehouse_id, s.company_id, s.product_state_id, 'count'::text
                    FROM count_units s
                    JOIN stock_location loc ON loc.id = s.location_id
                    WHERE NOT EXISTS (
                        SELECT 1 FROM stock_units st
                        WHERE st.product_id = s.product_id AND st.serial_key = s.serial_key
                          AND st.company_id = s.company_id
                    )
                ), reservations AS (
                    SELECT DISTINCT ON (serial.lot_id, so.company_id) serial.lot_id,
                           so.company_id, so.id AS order_id, so.user_id, so.validity_date
                    FROM sale_order_line_serial serial
                    JOIN sale_order_line line ON line.id = serial.sale_order_line_id
                    JOIN sale_order so ON so.id = line.order_id
                    -- Igual que rms_product_state: cualquier pedido no cancelado bloquea la caja.
                    WHERE so.state <> 'cancel'
                    ORDER BY serial.lot_id, so.company_id, so.id DESC, serial.id DESC
                ), board AS (
                    SELECT u.*, pt.categ_id, pt.list_price, pp.default_code,
                           COALESCE(pt.name->>'es_ES', pt.name->>'en_US') AS product_name,
                           CASE WHEN unit_state.code IN ('ex_demo', 'second_hand', 'demo')
                                    THEN unit_state.code
                                WHEN (unit_state.code = 'new' OR unit_state.code IS NULL)
                                     AND product_state.code = 'discontinued' THEN 'discontinued'
                           END AS board_state
                    FROM units u
                    JOIN product_product pp ON pp.id = u.product_id
                    JOIN product_template pt ON pt.id = pp.product_tmpl_id
                    LEFT JOIN product_state unit_state ON unit_state.id = u.product_state_id
                    LEFT JOIN product_state product_state ON product_state.id = pt.product_state_id
                )
                SELECT b.id, b.product_id, b.default_code, b.product_name,
                       CASE WHEN COALESCE(b.default_code, '') <> ''
                            THEN '[' || b.default_code || '] ' || b.product_name
                            ELSE b.product_name END AS product_label,
                       split_part(cat.parent_path, '/', 1)::integer AS brand_id,
                       b.serial, b.lot_id, b.warehouse_id, wh.name AS warehouse_name,
                       b.company_id, b.board_state, NULLIF(lot.custom_price, 0) AS unit_price,
                       b.list_price, company.currency_id,
                       CASE WHEN b.board_state = 'demo' THEN 'not_for_sale'
                            WHEN EXISTS (SELECT 1 FROM reservations any_reservation
                                         WHERE any_reservation.lot_id = b.lot_id) THEN 'reserved'
                            ELSE 'free' END AS situation,
                       reservation.user_id AS reserved_user_id,
                       reservation.order_id AS reserved_order_id,
                       reservation.validity_date AS reserved_until, b.source
                FROM board b
                LEFT JOIN product_category cat ON cat.id = b.categ_id
                JOIN res_company company ON company.id = b.company_id
                LEFT JOIN stock_warehouse wh ON wh.id = b.warehouse_id
                LEFT JOIN stock_lot lot ON lot.id = b.lot_id
                LEFT JOIN reservations reservation ON reservation.lot_id = b.lot_id
                    AND reservation.company_id = b.company_id
                WHERE b.board_state IS NOT NULL
            )
        """)
