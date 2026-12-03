from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools.safe_eval import safe_eval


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
            'categ_id': cls.env['product.category'].create({'name': 'Marca tablero'}).id,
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

    def test_board_list_state_and_default_search(self):
        lot = self._lot('BUSQUEDA-SERIE-ESPECIAL', 'ex_demo')
        row = self._rows(lot.name)
        board = self.env['rms.unit.state.board']
        list_arch = etree.fromstring(board.get_view(view_type='list')['arch'])
        state = list_arch.xpath("//field[@name='board_state']")
        self.assertEqual(len(state), 1)
        self.assertEqual(state[0].get('widget'), 'badge')
        self.assertTrue(any(key.startswith('decoration-') for key in state[0].attrib))

        search_arch = etree.fromstring(board.get_view(view_type='search')['arch'])
        first_field = search_arch.xpath('//search/field')[0]
        self.assertEqual(first_field.get('name'), 'product_name')
        filter_domain = first_field.get('filter_domain')
        for term in ('Equipo tablero', 'TABLERO-01', 'BUSQUEDA-SERIE-ESPECIAL'):
            domain = safe_eval(filter_domain, {'self': term})
            self.assertIn(row, board.search(domain))
        self.assertNotIn(row, board.search(safe_eval(filter_domain, {'self': 'NO-COINCIDE'})))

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

    def _other_company_warehouse(self):
        company = self.env['res.company'].create({'name': 'Empresa B tablero'})
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', company.id)], limit=1,
        )
        if not warehouse:
            warehouse = self.env['stock.warehouse'].create({
                'name': 'Nave B tablero', 'code': 'BTAB', 'company_id': company.id,
            })
        return company, warehouse

    def _reserve(self, lot, company=None):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'user_id': self.salesman.id,
            'company_id': (company or self.env.company).id,
            'validity_date': '2027-01-31',
        })
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': self.product.id, 'product_uom_qty': 1,
        })
        self.env['sale.order.line.serial'].create({
            'sale_order_line_id': line.id, 'lot_id': lot.id,
        })
        return order

    def test_other_company_reservation_hides_details(self):
        company_b, _warehouse_b = self._other_company_warehouse()
        lot = self._lot('BOARD-PRIVATE', 'ex_demo', stock=False)
        lot.company_id = False
        self.env['stock.quant']._update_available_quantity(
            self.product, self.location, 1, lot_id=lot,
        )
        self._reserve(lot, company_b)
        row = self._rows(lot.name)
        self.assertEqual(len(row), 1)
        self.assertEqual(row.company_id, self.env.company)
        self.assertEqual(row.situation, 'reserved')
        self.assertFalse(row.reserved_user_id)
        self.assertFalse(row.reserved_order_id)
        self.assertFalse(row.reserved_until)

    def test_stock_and_scan_same_serial_in_different_companies(self):
        company_b, warehouse_b = self._other_company_warehouse()
        lot = self._lot('BOARD-TWO-CO', 'ex_demo', stock=False)
        lot.company_id = False
        self.env['stock.quant']._update_available_quantity(
            self.product, warehouse_b.lot_stock_id, 1, lot_id=lot,
        )
        scan = self._scan('BOARD-TWO-CO', 'second_hand')
        self.env.flush_all()
        self.env.invalidate_all()
        rows = self.env['rms.unit.state.board'].sudo().with_context(
            allowed_company_ids=[self.env.company.id, company_b.id],
        ).search([('product_id', '=', self.product.id), ('serial', '=', lot.name)])
        self.assertEqual(len(rows), 2)
        by_company = {row.company_id.id: row for row in rows}
        self.assertEqual(set(by_company), {self.env.company.id, company_b.id})
        self.assertEqual(by_company[self.env.company.id].source, 'count')
        self.assertEqual(by_company[self.env.company.id].id, -scan.id)
        self.assertEqual(by_company[company_b.id].source, 'stock')
        self.assertEqual(by_company[company_b.id].id, lot.id * 1000 + company_b.id)
        self.assertNotEqual(*rows.ids)

    def test_internal_stock_balances_across_warehouses(self):
        other = self.env['stock.warehouse'].create({
            'name': 'Nave saldo tablero', 'code': 'STAB',
            'company_id': self.env.company.id,
        })
        lot = self._lot('BOARD-BALANCE', 'ex_demo')
        self.env['stock.quant']._update_available_quantity(
            self.product, other.lot_stock_id, -1, lot_id=lot,
        )
        self.assertFalse(self._rows(lot.name))

    def test_done_count_does_not_appear(self):
        scan = self._scan('BOARD-DONE', 'second_hand')
        self.assertTrue(self._rows('BOARD-DONE'))
        scan.session_id.state = 'done'
        self.assertFalse(self._rows('BOARD-DONE'))

    def test_salesman_reads_all_list_columns_without_stock_access(self):
        lot = self._lot('BOARD-SALES', 'ex_demo', price=400)
        order = self._reserve(lot)
        row = self._rows(lot.name)
        self.assertFalse(self.salesman.has_group('stock.group_stock_user'))
        with self.assertRaises(AccessError):
            self.env['stock.lot'].with_user(self.salesman).check_access('read')
        fields = [
            'product_label', 'serial', 'warehouse_name', 'currency_id', 'unit_price',
            'list_price', 'board_state', 'situation', 'reserved_user_id', 'reserved_until', 'source',
        ]
        board = self.env['rms.unit.state.board'].with_user(self.salesman)
        rows = board.search_read([('id', '=', row.id)], fields=fields)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['serial'], lot.name)
        self.assertEqual(rows[0]['unit_price'], 400)
        self.assertEqual(rows[0]['situation'], 'reserved')
        self.assertEqual(rows[0]['reserved_user_id'][0], self.salesman.id)
        self.assertEqual(str(rows[0]['reserved_until']), '2027-01-31')
        self.assertEqual(row.reserved_order_id, order)
        for field in ('warehouse_id', 'brand_id'):
            result = board.search_panel_select_range(field, enable_counters=True)
            self.assertTrue(result['values'])
        with self.assertRaises(AccessError):
            row.with_user(self.salesman).write({'serial': 'CAMBIO'})
