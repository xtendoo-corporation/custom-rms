import base64
import io
from unittest import skipUnless

from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.rms_sale_invoicing.hooks import post_init_hook, uninstall_hook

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
        cls.partner = cls.env["res.partner"].create({"name": "Cliente facturación"})
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.goods = cls._create_goods("Altavoz RMS")

    @classmethod
    def _create_goods(cls, name, **values):
        product = cls.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "is_storable": True,
                "list_price": 100.0,
                **values,
            }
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

    # 1. Producto nuevo creado sin política
    def test_new_goods_without_policy_invoice_delivered(self):
        template = self.env["product.template"].create({"name": "Bien sin política"})
        self.assertEqual(template.type, "consu")
        self.assertEqual(template.invoice_policy, "delivery")

    def test_new_goods_ignores_settings_default_but_respects_explicit_value(self):
        template = self.env["product.template"].create(
            {"name": "Bien por pedido", "invoice_policy": "order"}
        )
        self.assertEqual(template.invoice_policy, "order")
        from_context = (
            self.env["product.template"]
            .with_context(default_invoice_policy="order")
            .create({"name": "Bien por contexto"})
        )
        self.assertEqual(from_context.invoice_policy, "order")

    def test_new_variant_goods_invoice_delivered(self):
        product = self.env["product.product"].create({"name": "Variante sin política"})
        self.assertEqual(product.invoice_policy, "delivery")

    def test_form_goods_and_service(self):
        with Form(self.env["product.template"]) as form:
            form.name = "Bien desde formulario"
            self.assertEqual(form.invoice_policy, "delivery")
            form.type = "service"
            self.assertEqual(form.invoice_policy, "order")
            form.type = "consu"
            self.assertEqual(form.invoice_policy, "delivery")

    def test_type_change_does_not_return_goods_to_order(self):
        template = self.env["product.template"].create({"name": "Cambio de tipo"})
        template.type = "service"
        self.assertEqual(template.invoice_policy, "order")
        template.type = "consu"
        self.assertEqual(template.invoice_policy, "delivery")

    def test_goods_follow_sales_settings(self):
        settings = self.env["res.config.settings"].create({})
        self.assertEqual(settings.default_invoice_policy, "delivery")
        self.env["ir.default"].set("product.template", "invoice_policy", "order")
        template = self.env["product.template"].create(
            {"name": "Bien con Ajustes en pedido"}
        )
        self.assertEqual(template.invoice_policy, "order")

    def test_hooks_set_and_restore_sales_settings(self):
        ir_default = self.env["ir.default"]
        uninstall_hook(self.env)
        self.assertEqual(ir_default._get("product.template", "invoice_policy"), "order")
        post_init_hook(self.env)
        self.assertEqual(
            ir_default._get("product.template", "invoice_policy"), "delivery"
        )

    # 2. Producto creado con rms_product_import
    @skipUnless(openpyxl, "rms_product_import necesita openpyxl")
    def test_product_import_creates_goods_invoiced_on_delivery(self):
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
        sheet.append(
            ["Marca FAC", "FAC-IMPORT-1", "Producto importado", "", "", "", "00", 25]
        )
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
        self.assertEqual(template.type, "consu")
        self.assertEqual(template.invoice_policy, "delivery")

    # 3. Servicio nuevo
    def test_new_service_keeps_ordered_quantities(self):
        service = self.env["product.template"].create(
            {"name": "Instalación", "type": "service"}
        )
        self.assertEqual(service.invoice_policy, "order")
        explicit = self.env["product.template"].create(
            {"name": "Horas", "type": "service", "invoice_policy": "delivery"}
        )
        self.assertEqual(explicit.invoice_policy, "delivery")

    # 4. Pedido confirmado sin entregar y con entrega parcial
    def test_confirmed_order_invoices_only_delivered_quantities(self):
        order = self._confirmed_order(self.goods, 5.0)
        line = order.order_line
        self.assertEqual(line.qty_to_invoice, 0.0)
        self.assertEqual(line.untaxed_amount_to_invoice, 0.0)
        self.assertEqual(order.invoice_status, "no")

        self._deliver(order.picking_ids, 3.0)
        self.assertEqual(line.qty_delivered, 3.0)
        self.assertEqual(line.qty_to_invoice, 3.0)
        self.assertEqual(order.invoice_status, "to invoice")

        invoice = order._create_invoices()
        self.assertEqual(invoice.invoice_line_ids.quantity, 3.0)
        self.assertEqual(line.qty_to_invoice, 0.0)

    # 5. Devolución con abono
    def test_return_with_refund_proposes_credit_note(self):
        order = self._confirmed_order(self.goods, 5.0)
        picking = order.picking_ids
        self._deliver(picking, 5.0)
        order._create_invoices().action_post()

        return_form = Form(
            self.env["stock.return.picking"].with_context(
                active_ids=picking.ids,
                active_id=picking.id,
                active_model="stock.picking",
            )
        )
        return_wizard = return_form.save()
        return_wizard.product_return_moves.write({"quantity": 2.0, "to_refund": True})
        return_picking = self.env["stock.picking"].browse(
            return_wizard.action_create_returns()["res_id"]
        )
        self._deliver(return_picking, 2.0)

        line = order.order_line
        self.assertEqual(line.qty_delivered, 3.0)
        self.assertEqual(line.qty_to_invoice, -2.0)
        self.assertEqual(order.invoice_status, "to invoice")
        credit_note = order._create_invoices(final=True)
        self.assertEqual(credit_note.move_type, "out_refund")
        self.assertEqual(credit_note.invoice_line_ids.quantity, 2.0)

    # 6. Pedido confirmado antes del cambio
    def test_order_confirmed_before_change_is_fixed_by_recompute(self):
        product = self._create_goods("Bien antiguo", invoice_policy="order")
        self.assertEqual(product.invoice_policy, "order")
        order = self._confirmed_order(product, 4.0)
        line = order.order_line
        self.assertEqual(line.qty_to_invoice, 4.0)
        self.assertEqual(order.invoice_status, "to invoice")

        product.product_tmpl_id.write({"invoice_policy": "delivery"})
        # Odoo no recalcula los pedidos confirmados al cambiar la política
        self.assertEqual(line.qty_to_invoice, 4.0)

        order._rms_recompute_invoicing()
        self.assertEqual(line.qty_to_invoice, 0.0)
        self.assertEqual(line.untaxed_amount_to_invoice, 0.0)
        self.assertEqual(line.invoice_status, "no")
        self.assertEqual(order.invoice_status, "no")

        self._deliver(order.picking_ids, 1.0)
        self.assertEqual(line.qty_to_invoice, 1.0)
        self.assertEqual(order.invoice_status, "to invoice")

    def test_recompute_keeps_service_lines_to_invoice(self):
        service = self.env["product.product"].create(
            {"name": "Montaje", "type": "service", "list_price": 50.0}
        )
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": self.goods.id, "product_uom_qty": 2.0}),
                    (0, 0, {"product_id": service.id, "product_uom_qty": 1.0}),
                ],
            }
        )
        order.action_confirm()
        order._rms_recompute_invoicing()
        goods_line, service_line = order.order_line
        self.assertEqual(goods_line.qty_to_invoice, 0.0)
        self.assertEqual(service_line.qty_to_invoice, 1.0)
        self.assertEqual(order.invoice_status, "to invoice")
