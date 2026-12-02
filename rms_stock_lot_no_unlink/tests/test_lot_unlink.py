from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestLotUnlink(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group_user = cls.env.ref('stock.group_stock_user')
        group_manager = cls.env.ref('stock.group_stock_manager')
        mk = cls.env['res.users'].with_context(no_reset_password=True).create
        cls.user = mk({'name': 'U', 'login': 'u_lot', 'group_ids': [(6, 0, [group_user.id, cls.env.ref('base.group_user').id])]})
        cls.manager = mk({'name': 'M', 'login': 'm_lot', 'group_ids': [(6, 0, [group_manager.id, cls.env.ref('base.group_user').id])]})
        cls.product = cls.env['product.product'].create({'name': 'P', 'is_storable': True, 'tracking': 'serial'})

    def test_user_creates_and_writes_but_cannot_unlink(self):
        lot = self.env['stock.lot'].with_user(self.user).create({'name': 'S1', 'product_id': self.product.id})
        lot.write({'ref': 'x'})
        self.assertEqual(lot.ref, 'x')
        with self.assertRaises(AccessError):
            lot.unlink()

    def test_manager_and_sudo_can_unlink(self):
        lot = self.env['stock.lot'].create({'name': 'S2', 'product_id': self.product.id})
        lot.with_user(self.manager).unlink()
        lot = self.env['stock.lot'].create({'name': 'S3', 'product_id': self.product.id})
        lot.sudo().unlink()
