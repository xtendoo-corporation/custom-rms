from markupsafe import Markup

from odoo import Command
from odoo.tests import tagged

from .common import DeliveryCheckCommon


@tagged('post_install', '-at_install')
class TestDepositKindNote(DeliveryCheckCommon):

    def _deposit(self, **extra):
        Cession = self.env['stock.cession'].with_user(self.operator)
        defaults = Cession.default_get(['location_src_id', 'location_dest_id', 'company_id'])
        return Cession.create(dict(defaults, partner_id=self.partner.id, rms_line_ids=[
            Command.create({'product_id': self.galaxy.id, 'quantity': 1})], **extra))

    def test_kind_default_and_filter(self):
        loan = self._deposit()
        sale = self._deposit(rms_deposit_kind='sale')
        self.assertEqual(loan.rms_deposit_kind, 'loan')
        found = self.env['stock.cession'].search([('rms_deposit_kind', '=', 'sale')])
        self.assertIn(sale, found)
        self.assertNotIn(loan, found)
        groups = self.env['stock.cession'].read_group(
            [('id', 'in', (loan | sale).ids)], ['rms_deposit_kind'], ['rms_deposit_kind'])
        self.assertEqual({g['rms_deposit_kind'] for g in groups}, {'loan', 'sale'})

    def test_last_note(self):
        deposit = self._deposit()
        self.assertFalse(deposit.rms_last_note)
        deposit.message_post(body=Markup('<p>LP – préstamo largo plazo a feria</p>'), subtype_xmlid='mail.mt_note', message_type='comment')
        self.assertEqual(deposit.rms_last_note, 'LP – préstamo largo plazo a feria')
        # un mensaje (no nota) no cuenta
        deposit.message_post(body='Mensaje al cliente', subtype_xmlid='mail.mt_comment', message_type='comment')
        self.assertEqual(deposit.rms_last_note, 'LP – préstamo largo plazo a feria')
        # la última nota manda y se corta a ~40 caracteres
        deposit.message_post(body=Markup('<p>' + 'x' * 100 + '</p>'), subtype_xmlid='mail.mt_note', message_type='comment')
        self.assertEqual(deposit.rms_last_note, 'x' * 40 + '…')
