from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestUnitStateBoard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.states = {
            code: cls.env.ref('rms_product_state.state_' + code)
            for code in ('new', 'demo', 'ex_demo', 'second_hand', 'discontinued')
        }
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1,
        )
        cls.location = cls.warehouse.lot_stock_id
        cls.product = cls.env['product.product'].create({
            'name': 'Equipo tablero', 'default_code': 'TABLERO-01',
            'is_storable': True, 'tracking': 'serial', 'list_price': 1000,
        })
        cls.salesman = new_test_user(
            cls.env, login='board_salesman', groups='sales_team.group_sale_salesman',
        )
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente tablero'})

    def _lot(self, serial, state, product=None, price=0, stock=True):
        product = product or self.product
        lot = self.env['stock.lot'].create({
            'name': serial, 'product_id': product.id,
            'company_id': self.env.company.id,
            'product_state_id': self.states[state].id, 'custom_price': price,
        })
        if stock:
            self.env['stock.quant']._update_available_quantity(
                product, self.location, 1, lot_id=lot,
            )
        return lot

    def _rows(self, serial, product=None):
        # La vista SQL lee las tablas subyacentes; vaciar los cambios pendientes
        # e invalidar la caché permite observar también cambios posteriores.
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env['rms.unit.state.board'].search([
            ('product_id', '=', (product or self.product).id), ('serial', '=', serial),
        ])

    def _scan(self, serial, state, **values):
        session = values.pop('session', None)
        if not session:
            session = self.env['rms.stock.count.session'].create({'location_id': self.location.id})
        operator = self.env['rms.stock.count.operator'].create({
            'session_id': session.id, 'name': 'Operario tablero',
        })
        vals = {
            'session_id': session.id, 'operator_id': operator.id, 'code': serial,
            'scan_type': 'serial', 'lot_name': serial, 'product_id': self.product.id,
            'product_state_id': self.states[state].id,
        }
        vals.update(values)
        return self.env['rms.stock.count.scan'].create(vals)

    def test_ex_demo_and_reservation(self):
        lot = self._lot('BOARD-EX', 'ex_demo', price=725)
        row = self._rows(lot.name)
        self.assertEqual(len(row), 1)
        self.assertEqual((row.board_state, row.situation, row.source), ('ex_demo', 'free', 'stock'))
        self.assertEqual(row.unit_price, 725)
        self.assertEqual(row.list_price, 1000)
        self.assertEqual(row.warehouse_id, self.warehouse)

        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'user_id': self.salesman.id,
            'validity_date': '2027-01-31',
        })
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 1,
        })
        self.env['sale.order.line.serial'].create({
            'sale_order_line_id': line.id, 'lot_id': lot.id,
        })
        row = self._rows(lot.name)
        self.assertEqual(row.situation, 'reserved')
        self.assertEqual(row.reserved_user_id, self.salesman)
        self.assertEqual(row.reserved_order_id, order)
        self.assertEqual(str(row.reserved_until), '2027-01-31')
        order.action_cancel()
        row = self._rows(lot.name)
        self.assertEqual(row.situation, 'free')
        self.assertFalse(row.reserved_order_id)

    def test_demo_and_new(self):
        demo = self._lot('BOARD-DEMO', 'demo')
        new = self._lot('BOARD-NEW', 'new')
        row = self._rows(demo.name)
        self.assertEqual(len(row), 1)
        self.assertEqual((row.board_state, row.situation), ('demo', 'not_for_sale'))
        self.assertFalse(self._rows(new.name))

    def test_new_unit_of_discontinued_product(self):
        product = self.env['product.product'].create({
            'name': 'Equipo descontinuado', 'is_storable': True, 'tracking': 'serial',
            'product_state_id': self.states['discontinued'].id,
        })
        lot = self._lot('BOARD-DISC', 'new', product=product)
        row = self._rows(lot.name, product)
        self.assertEqual(len(row), 1)
        self.assertEqual(row.board_state, 'discontinued')
        self.assertEqual(row.situation, 'free')

    def test_count_replaced_by_stock(self):
        self._scan('BOARD-COUNT', 'second_hand')
        row = self._rows('BOARD-COUNT')
        self.assertEqual(len(row), 1)
        self.assertEqual((row.board_state, row.source), ('second_hand', 'count'))
        self.assertFalse(row.lot_id)
        self.assertEqual(row.warehouse_id, self.warehouse)
        lot = self._lot('BOARD-COUNT', 'second_hand', price=510)
        row = self._rows('BOARD-COUNT')
        self.assertEqual(len(row), 1)
        self.assertEqual(row.source, 'stock')
        self.assertEqual(row.lot_id, lot)
        self.assertEqual(row.unit_price, 510)

    def test_latest_valid_count_and_existing_lot(self):
        lot = self._lot('BOARD-READ', 'new', price=333, stock=False)
        self._scan('BOARD-READ', 'ex_demo', scanned_at='2026-01-01 10:00:00')
        self._scan('BOARD-READ', 'second_hand', scanned_at='2026-01-02 10:00:00')
        self._scan('BOARD-READ', 'demo', scanned_at='2026-01-03 10:00:00', ignored=True)
        row = self._rows('BOARD-READ')
        self.assertEqual(len(row), 1)
        self.assertEqual((row.board_state, row.source), ('second_hand', 'count'))
        self.assertEqual(row.lot_id, lot)
        self.assertEqual(row.unit_price, 333)

    def test_salesman_reads_all_list_columns_without_stock_access(self):
        lot = self._lot('BOARD-SALES', 'ex_demo', price=400)
        row = self._rows(lot.name)
        self.assertFalse(self.salesman.has_group('stock.group_stock_user'))
        with self.assertRaises(AccessError):
            self.env['stock.lot'].with_user(self.salesman).check_access('read')
        fields = [
            'product_id', 'default_code', 'product_name', 'brand_id', 'serial',
            'lot_id', 'warehouse_id', 'company_id', 'board_state', 'unit_price',
            'list_price', 'currency_id', 'situation', 'reserved_user_id',
            'reserved_order_id', 'reserved_until', 'source',
        ]
        rows = self.env['rms.unit.state.board'].with_user(self.salesman).search_read(
            [('id', '=', row.id)], fields=fields,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['serial'], lot.name)
        self.assertEqual(rows[0]['unit_price'], 400)
        with self.assertRaises(AccessError):
            row.with_user(self.salesman).write({'serial': 'CAMBIO'})
