# -*- coding: utf-8 -*-

from odoo.tests import TransactionCase, tagged

from ..models.stock_lot import rms_short_label_title


@tagged("post_install", "-at_install")
class TestLabelTitle(TransactionCase):

    def test_short_titles(self):
        cases = [
            ("Superficie DiGiCo S31. 2ª Mano.", "DiGiCo", "S31-WS", "DiGiCo S31"),
            ("Superficie Digico SD12. HMA. 2ª Mano.", "DiGiCo", "SD12-HMA-W", "DiGiCo SD12 + HMA"),
            ("Superficie Digico SD9 2P. Core2. Waves.", "DiGiCo", "SD9-WS-2P-W", "DiGiCo SD9 2P + Core2 + Waves"),
            ("Superficie DiGiCo SD8-24 Core2 2ª Mano.", "DiGiCo", "SD824CORE2", "DiGiCo SD8-24 Core2"),
            ("UPA-2P - Caja compacta autoamplificada de cobertura estrecha.", "Meyer Sound", "0907700102", "Meyer Sound UPA-2P"),
            ("Mesa Yamaha CL5. 2ª mano", "Yamaha", "YAM-CL5", "Yamaha CL5"),
            ("Mesa de Mezclas Allen & Heat SQ-5. 2ª Mano.", "", "ALLEN-SQ-5", "Allen & Heat SQ-5"),
            ("URX-P41D/K42", "Sony", "4548736131910", "Sony URX-P41D/K42"),
            ("SERIES9 Omnidirectional (IP57 waterproof) Lavalier Microphone with ENDURE Lemo-style connector. Color: Beige.", "Point Source", "GO-9WL-SK-BE", "Point Source GO-9WL-SK-BE"),
            ("HARVEY Pro 8x24", "DSPecialists (Harvey)", "HARVEY Pro 8x24", "HARVEY Pro 8x24"),
            ("ALA10T. ALA10T", "AtlasIED", "ALA10T", "AtlasIED ALA10T"),
            ("SONYSONIC-1", "Sony", "X1", "Sony SONYSONIC-1"),
        ]
        for name, brand, code, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(rms_short_label_title(name, brand, code), expected)

    def test_explicit_label_name(self):
        product = self.env["product.product"].create({
            "name": "Superficie DiGiCo S31", "rms_label_name": "  Título propio  ",
        })
        lot = self.env["stock.lot"].create({"name": "LABEL-TEST", "product_id": product.id})
        self.assertEqual(lot._rms_label_title(), "Título propio")
