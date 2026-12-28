import base64
import io
from unittest import skipUnless

from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.rms_sale_invoicing.hooks import post_init_hook

try:
    import openpyxl
except ImportError:  # pragma: no cover - dependencia de rms_product_import
    openpyxl = None


@tagged("post_install", "-at_install")
class TestRmsSaleInvoicing(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        # Como si alguien hubiera guardado Ajustes de Ventas con «lo pedido»
        cls.env["ir.default"].set("product.template", "invoice_policy", "order")
        cls.partner = cls.env["res.partner"].create({"name": "Cliente facturación"})
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.storable = cls._create_storable("Altavoz RMS")

    @classmethod
    def _create_storable(cls, name, **values):
        product = cls.env["product.product"].create(
            {"name": name, "is_storable": True, "list_price": 100.0, **values}
        )
        cls.env["stock.quant"]._update_available_quantity(
            product, cls.warehouse.lot_stock_id, 20.0
        )
        return product

    def _confirmed_order(self, product, quantity=5.0):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": product.id, "product_uom_qty": quantity}),
                ],
            }
        )
        order.action_confirm()
        return order

    def _deliver(self, picking, quantity):
        """Entrega ``quantity`` del albarán; si es parcial, deja pendiente el resto."""
        picking.move_ids.write({"quantity": quantity, "picked": True})
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")

    # Creación
    def test_new_storable_invoices_delivered(self):
        self.assertEqual(self.storable.invoice_policy, "delivery")
        template = self.env["product.template"].create(
            {"name": "Mesa de mezclas", "is_storable": True}
        )
        self.assertEqual(template.invoice_policy, "delivery")

    def test_new_non_storable_goods_and_service_keep_ordered(self):
        consumable = self.env["product.template"].create({"name": "Cinta"})
        self.assertEqual(consumable.type, "consu")
        self.assertEqual(consumable.invoice_policy, "order")
        service = self.env["product.template"].create(
            {"name": "Instalación", "type": "service"}
        )
        self.assertEqual(service.invoice_policy, "order")

    def test_explicit_policy_is_respected(self):
        template = self.env["product.template"].create(
            {"name": "Por pedido", "is_storable": True, "invoice_policy": "order"}
        )
        self.assertEqual(template.invoice_policy, "order")
        from_context = (
            self.env["product.template"]
            .with_context(default_invoice_policy="order")
            .create({"name": "Por contexto", "is_storable": True})
        )
        self.assertEqual(from_context.invoice_policy, "order")

    def test_track_inventory_toggle(self):
        template = self.env["product.template"].create({"name": "Cable"})
        self.assertEqual(template.invoice_policy, "order")
        template.is_storable = True
        self.assertEqual(template.invoice_policy, "delivery")
        template.is_storable = False
        self.assertEqual(template.invoice_policy, "order")

    def test_form_track_inventory(self):
        with Form(self.env["product.template"]) as form:
            form.name = "Etapa de potencia"
            self.assertEqual(form.invoice_policy, "order")
            form.is_storable = True
            self.assertEqual(form.invoice_policy, "delivery")

    @skipUnless(openpyxl, "rms_product_import necesita openpyxl")
    def test_product_import_follows_track_inventory(self):
        if "product.import.wizard" not in self.env:
            self.skipTest("rms_product_import no está instalado")
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(
            [
                "Marca",
                "Referencia",
                "Articulo",
                "Descripcion",
                "Familia",
                "Subfamilia",
                "Vendible",
                "Precio de venta",
            ]
        )
        sheet.append(["Marca FAC", "FAC-IMPORT-1", "Importado", "", "", "", "00", 25])
        stream = io.BytesIO()
        workbook.save(stream)
        wizard = self.env["product.import.wizard"].create(
            {
                "excel_file": base64.b64encode(stream.getvalue()),
                "file_name": "productos.xlsx",
            }
        )
        wizard.action_import()
        template = self.env["product.template"].search(
            [("default_code", "=", "FAC-IMPORT-1")]
        )
        self.assertEqual(len(template), 1)
        expected = "delivery" if template.is_storable else "order"
        self.assertEqual(template.invoice_policy, expected)
        template.is_storable = True
        self.assertEqual(template.invoice_policy, "delivery")

    # Instalación
    def test_post_init_hook_updates_existing_storables(self):
        archived = self.env["product.template"].create(
            {"name": "Archivado", "is_storable": True, "invoice_policy": "order"}
        )
        archived.active = False
        service = self.env["product.template"].create(
            {"name": "Portes", "type": "service"}
        )
        post_init_hook(self.env)
        self.assertEqual(archived.invoice_policy, "delivery")
        self.assertEqual(service.invoice_policy, "order")

    # Facturación (estándar de Odoo con la política de entregado)
    def test_confirmed_order_invoices_only_delivered_quantities(self):
        order = self._confirmed_order(self.storable, 5.0)
        line = order.order_line
        self.assertEqual(line.qty_to_invoice, 0.0)
        self.assertEqual(order.invoice_status, "no")

        self._deliver(order.picking_ids, 3.0)
        self.assertEqual(line.qty_to_invoice, 3.0)
        self.assertEqual(order.invoice_status, "to invoice")

        invoice = order._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.quantity, 3.0)
        self.assertEqual(line.qty_to_invoice, 0.0)

    def test_return_with_refund_proposes_credit_note(self):
        order = self._confirmed_order(self.storable, 5.0)
        picking = order.picking_ids
        self._deliver(picking, 5.0)
        order._create_invoices().action_post()

        return_wizard = Form(
            self.env["stock.return.picking"].with_context(
                active_ids=picking.ids,
                active_id=picking.id,
                active_model="stock.picking",
            )
        ).save()
        return_wizard.product_return_moves.write({"quantity": 2.0, "to_refund": True})
        return_picking = self.env["stock.picking"].browse(
            return_wizard.action_create_returns()["res_id"]
        )
        self._deliver(return_picking, 2.0)

        self.assertEqual(order.order_line.qty_to_invoice, -2.0)
        credit_note = order._create_invoices(final=True)
        self.assertEqual(credit_note.move_type, "out_refund")
        self.assertEqual(credit_note.invoice_line_ids.quantity, 2.0)

    def test_service_line_invoiced_on_order(self):
        service = self.env["product.product"].create(
            {"name": "Montaje", "type": "service", "list_price": 50.0}
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": self.storable.id, "product_uom_qty": 2.0}),
                    (0, 0, {"product_id": service.id, "product_uom_qty": 1.0}),
                ],
            }
        )
        order.action_confirm()
        storable_line, service_line = order.order_line
        self.assertEqual(storable_line.qty_to_invoice, 0.0)
        self.assertEqual(service_line.qty_to_invoice, 1.0)
