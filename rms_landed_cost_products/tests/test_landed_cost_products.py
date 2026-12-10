from odoo.tests import tagged
from odoo.tests.common import TransactionCase

EXPECTED = {
    'product_landed_aranceles': '600000100',
    'product_landed_transportes': '600000200',
    'product_landed_plastico': '600000300',
}


@tagged('post_install', '-at_install')
class TestLandedCostProducts(TransactionCase):

    def test_products_config(self):
        company = self.env.ref('base.main_company')
        for xmlid, code in EXPECTED.items():
            tmpl = self.env.ref('rms_landed_cost_products.%s' % xmlid)
            self.assertEqual(tmpl.type, 'service')
            self.assertTrue(tmpl.landed_cost_ok)
            self.assertFalse(tmpl.is_storable)
            self.assertFalse(tmpl.company_id)
            account = self.env['account.account'].with_company(company).search(
                [('code', '=', code), ('company_ids', 'in', company.id)], limit=1)
            if account:  # la cuenta no se inventa: solo se comprueba si existe
                self.assertEqual(
                    tmpl.with_company(company).property_account_expense_id, account)

    def test_landed_cost_flow(self):
        """Los tres productos sirven en un coste en destino sobre una recepción."""
        company = self.env.company
        categ = self.env['product.category'].create({
            'name': 'Test AVCO', 'property_cost_method': 'average'})
        goods = self.env['product.product'].create({
            'name': 'Mercancia test', 'is_storable': True, 'categ_id': categ.id,
            'standard_price': 10.0})
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.env.ref('stock.picking_type_in').id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': self.env.ref('stock.stock_location_stock').id,
            'move_ids': [(0, 0, {
                'product_id': goods.id, 'product_uom_qty': 10, 'product_uom': goods.uom_id.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': self.env.ref('stock.stock_location_stock').id,
            })],
        })
        picking.action_confirm()
        picking.move_ids.quantity = 10
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        lines = []
        for xmlid in EXPECTED:
            prod = self.env.ref('rms_landed_cost_products.%s' % xmlid).product_variant_id
            lines.append((0, 0, {'product_id': prod.id, 'name': prod.name, 'price_unit': 10.0,
                                 'split_method': 'by_current_cost_price'}))
        landed = self.env['stock.landed.cost'].create({
            'picking_ids': [(6, 0, picking.ids)], 'cost_lines': lines})
        landed.compute_landed_cost()
        landed.button_validate()
        self.assertEqual(landed.state, 'done')
        # 10 uds a 10 + 30 de costes en destino -> coste medio 13
        self.assertAlmostEqual(goods.with_company(company).standard_price, 13.0)
        # Sin cuenta en la línea, Odoo usa la de gasto del producto al validar.
        for xmlid, code in EXPECTED.items():
            prod = self.env.ref('rms_landed_cost_products.%s' % xmlid).product_variant_id
            account = prod.with_company(company)._get_product_accounts()['expense']
            self.assertEqual(account.code, code)
