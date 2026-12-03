from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestWaiverV7(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({'name': 'Cliente condonación'})
        cls.product = cls.env['product.product'].create({'name': 'Equipo condonación', 'list_price': 100, 'is_storable': True, 'tracking': 'serial'})
        cls.technician = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Técnico condonación', 'login': 'waiver_technician',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id,
                                      cls.env.ref('rms_repair_sat.group_sat_technician').id])]})
        cls.approver = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Dirección condonación', 'login': 'waiver_approver',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id,
                                      cls.env.ref('rms_repair_sat.group_sat_technician').id,
                                      cls.env.ref('rms_repair_sat.group_sat_waiver_approver').id])]})

    def _repair(self):
        repair = self.env['repair.order'].create({'partner_id': self.customer.id, 'product_id': self.product.id,
                                                 'rms_warranty_rejected': True, 'rms_swap_done': True})
        repair.action_rms_create_charge_invoice()
        return repair

    def test_approval_and_access(self):
        repair = self._repair()
        repair.with_user(self.technician)._rms_request_waiver('Atención comercial')
        with self.assertRaises(AccessError):
            repair.with_user(self.technician).action_rms_approve_waiver()
        with self.assertRaises(AccessError):
            repair.with_user(self.technician).write({'rms_waiver_state': 'approved'})
        repair.with_user(self.approver).action_rms_approve_waiver()
        self.assertEqual(repair.rms_waiver_state, 'approved')
        self.assertEqual(repair.rms_waiver_approver_id, self.approver)
        self.assertTrue(repair.rms_charge_invoice_id.invoice_line_ids)
        self.assertEqual(repair.rms_charge_invoice_id.amount_total, 0)

    def test_rejection_and_duplicates(self):
        repair = self._repair()
        amount = repair.rms_charge_invoice_id.amount_total
        self.assertGreater(amount, 0)
        with self.assertRaises(UserError):
            repair.action_rms_create_charge_invoice()
        repair.with_user(self.technician)._rms_request_waiver('Cortesía')
        repair.with_user(self.approver).action_rms_reject_waiver()
        self.assertEqual(repair.rms_charge_invoice_id.amount_total, amount)
        self.assertEqual(repair.rms_waiver_state, 'rejected')
        with self.assertRaises(UserError):
            repair.with_user(self.approver).action_rms_approve_waiver()

    def test_missing_invoice_and_reason(self):
        repair = self.env['repair.order'].create({'partner_id': self.customer.id, 'product_id': self.product.id})
        with self.assertRaises(UserError):
            repair.with_user(self.technician)._rms_request_waiver('Motivo')
        repair = self._repair()
        with self.assertRaises(UserError):
            repair.with_user(self.technician)._rms_request_waiver('  ')

    def test_spare_approval(self):
        invoice = self.env['account.move'].create({'move_type': 'out_invoice', 'partner_id': self.customer.id,
            'invoice_line_ids': [Command.create({'product_id': self.product.id, 'quantity': 1, 'price_unit': 100})]})
        lot = self.env['stock.lot'].create({'name': 'WAIVER-SPARE', 'product_id': self.product.id,
                                           'company_id': self.env.company.id})
        spare = self.env['rms.warranty.spare'].create({'partner_id': self.customer.id,
            'spare_product_id': self.product.id, 'spare_lot_id': lot.id, 'site': 'madrid', 'invoice_id': invoice.id})
        spare.with_user(self.technician)._rms_request_waiver('Atención comercial')
        spare.with_user(self.approver).action_rms_approve_waiver()
        self.assertTrue(invoice.invoice_line_ids)
        self.assertEqual(invoice.amount_total, 0)
