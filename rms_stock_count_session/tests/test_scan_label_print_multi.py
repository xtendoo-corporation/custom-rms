# -*- coding: utf-8 -*-

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestScanLabelPrintMulti(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1,
        )
        cls.session = cls.env["rms.stock.count.session"].create({
            "location_id": warehouse.lot_stock_id.id,
        })
        Operator = cls.env["rms.stock.count.operator"]
        cls.operator = Operator.browse(
            Operator.scanner_join(cls.session.id, "Etiquetas")["operator"]["id"],
        )
        cls.serial_product = cls.env["product.product"].create({
            "name": "RMSTEST Etiquetas múltiples", "is_storable": True,
            "tracking": "serial",
        })
        cls.quantity_product = cls.env["product.product"].create({
            "name": "RMSTEST Etiquetas por cantidad", "is_storable": True,
            "tracking": "none",
        })
        cls.existing_lot = cls.env["stock.lot"].create({
            "name": "RMSTEST-LABEL-EXISTING", "product_id": cls.serial_product.id,
        })
        cls.Scan = cls.env["rms.stock.count.scan"]

    def _scan(self, code, **values):
        return self.Scan.create(dict({
            "session_id": self.session.id,
            "operator_id": self.operator.id,
            "code": code,
            "raw_code": code,
            "scan_type": "serial",
            "product_id": self.serial_product.id,
            "lot_name": code,
            "quantity": 1,
        }, **values))

    def _assert_report(self, action, lots):
        self.assertEqual(action["type"], "ir.actions.report")
        self.assertEqual(action["report_type"], "qweb-pdf")
        self.assertEqual(
            action["report_name"],
            "rms_stock_lot_label_print.report_lot_label_10x5_document",
        )
        self.assertEqual(action["context"]["active_ids"], lots.ids)

    def test_mixed_selection_prints_both_serials_and_skips_quantity(self):
        existing = self._scan(self.existing_lot.name, lot_id=self.existing_lot.id)
        new = self._scan("RMSTEST-LABEL-NEW", is_new_lot=True)
        quantity = self._scan(
            "RMSTEST-LABEL-QTY", scan_type="product",
            product_id=self.quantity_product.id, lot_name=False, quantity=5,
        )
        scans = existing | new | quantity
        count_before = self.Scan.search_count([("session_id", "=", self.session.id)])

        action = scans.action_print_labels()

        self.assertEqual(action["type"], "ir.actions.client")
        self.assertEqual(action["tag"], "display_notification")
        self.assertTrue(new.lot_id)
        self.assertEqual(new.lot_id.name, "RMSTEST-LABEL-NEW")
        self.assertEqual(new.lot_id.product_id, self.serial_product)
        self.assertFalse(new.is_new_lot)
        self.assertEqual(existing.lot_id, self.existing_lot)
        self.assertFalse(quantity.lot_id)
        self._assert_report(action["params"]["next"], existing.lot_id | new.lot_id)
        self.assertEqual(
            self.Scan.search_count([("session_id", "=", self.session.id)]), count_before,
        )

    def test_quantity_only_selection_raises_user_error(self):
        quantity = self._scan(
            "RMSTEST-LABEL-QTY-ONLY", scan_type="product",
            product_id=self.quantity_product.id, lot_name=False, quantity=3,
        )
        with self.assertRaises(UserError):
            quantity.action_print_labels()
        self.assertFalse(quantity.lot_id)

    def test_closed_session_can_print_labels(self):
        scan = self._scan(self.existing_lot.name, lot_id=self.existing_lot.id)
        self.session.write({"state": "review"})
        self.operator.write({"done": True})

        action = scan.action_print_labels()

        self._assert_report(action, self.existing_lot)
        self.assertEqual(self.session.state, "review")
