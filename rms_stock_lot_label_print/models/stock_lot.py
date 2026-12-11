# -*- coding: utf-8 -*-

import base64
import logging
import re
import unicodedata

from odoo import fields, models

_logger = logging.getLogger(__name__)

REPLACEMENT_REASONS = [
    ("no_label", "Sin caja / etiqueta original (nº de serie grabado en el equipo)"),
    ("damaged", "Etiqueta original dañada o ilegible"),
    ("multi", "Caja con varios equipos"),
    ("other", "Otro motivo"),
]


def _normalized(value):
    return "".join(
        char for char in unicodedata.normalize("NFKD", value or "")
        if not unicodedata.combining(char)
    ).casefold().strip()


def rms_short_label_title(name, brand, default_code):
    """Build a compact label title without requiring an Odoo environment."""
    brand = (brand or "").strip()
    name = re.sub(r"2[ªºa¦]?\s*mano", "", name or "", flags=re.I)
    name = re.split(r"\s+-\s*(?=[^\W\d_])", name, maxsplit=1)[0]
    segments = [part.strip() for part in re.split(r"\.\s+|\.$", name) if part.strip()]
    model = segments[0] if segments else ""
    if brand:
        model = re.sub(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", " ", model, flags=re.I)
        for word in brand.split():
            if len(word) >= 4:
                model = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", " ", model, flags=re.I)
    generic = r"(?:mesa\s+de\s+mezclas|consola\s+de\s+mezclas|stage\s+rack|superficie|mesa|consola|tarjeta|etapa|altavoz|caja|procesador|micr[oó]fono)"
    model = re.sub(r"^\s*(?:" + generic + r"\b\s*)+", "", model, flags=re.I)
    pieces = re.split(r",|\s+(?:con|para)\s+", model, maxsplit=1, flags=re.I)
    if pieces[0].strip():
        model = pieces[0]
    model = " ".join(model.split()).strip()
    if not model or len(model) > 20:
        code = (default_code or "").strip()
        model = code if any(char.isalpha() for char in code) else model[:20].rstrip()
    extras = []
    for segment in segments[1:]:
        segment = " ".join(segment.split())
        if len(segment) <= 8 and _normalized(segment) not in _normalized(model):
            extras.append(segment)
            if len(extras) == 2:
                break
    title = " + ".join([part for part in [model, *extras] if part])
    # No repetir la marca si el título ya la nombra ("HARVEY Pro 8x24" en la
    # categoría "DSPecialists (Harvey)").
    brand_words = [w for w in re.findall(r"\w+", _normalized(brand)) if len(w) >= 4]
    if brand and not any(
        re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", _normalized(title))
        for w in brand_words or [_normalized(brand)]
    ):
        title = " ".join(part for part in (brand, title) if part)
    return title


class StockLot(models.Model):
    _inherit = "stock.lot"

    rms_label_barcode_image = fields.Binary(
        string="Código de barras (etiqueta)",
        compute="_compute_rms_label_barcode_image",
    )
    rms_replacement_label = fields.Boolean(
        string="Etiqueta sustituta",
        copy=False,
        help="Se ha impreso una etiqueta propia para este número de serie "
             "porque la original del fabricante falta o no se puede leer.",
    )
    rms_replacement_reason = fields.Selection(
        REPLACEMENT_REASONS, string="Motivo de la etiqueta sustituta", copy=False,
    )
    rms_label_printed_date = fields.Datetime(
        string="Última impresión de etiqueta", copy=False, readonly=True,
    )

    def _rms_label_title(self):
        self.ensure_one()
        product = self.product_id
        template = product.product_tmpl_id
        if template.rms_label_name and template.rms_label_name.strip():
            return template.rms_label_name.strip()
        category = product.categ_id
        ancestors = []
        while category:
            ancestors.append(category.name or "")
            category = category.parent_id
        ancestors.reverse()
        # La marca es el primer nivel que no sea un contenedor genérico
        # ("All / DiGiCo", "Descatalogado / Meyer Sound").
        while ancestors and _normalized(ancestors[0]) in {"all", "todos", "descatalogado"}:
            ancestors.pop(0)
        brand = ancestors[0] if ancestors else ""
        if _normalized(brand) in {
            "varios", "sin marca", "all", "todos", "tienda",
            "servicio tecnico", "productos especiales", "descatalogado",
        }:
            brand = ""
        return rms_short_label_title(product.name, brand, product.default_code)

    def _compute_rms_label_barcode_image(self):
        Report = self.env["ir.actions.report"]
        for lot in self:
            if not lot.name:
                lot.rms_label_barcode_image = False
                continue
            try:
                barcode = Report.barcode(
                    # Sin margen propio (lo pone la plantilla) y en 5:1 para
                    # que ocupe casi todo el ancho: barras más gruesas.
                    "Code128", lot.name, width=1200, height=240, humanreadable=0,
                    quiet=0,
                )
                lot.rms_label_barcode_image = base64.b64encode(barcode)
            except Exception:
                _logger.exception(
                    "No se pudo generar el código de barras para el número de serie %s",
                    lot.name,
                )
                lot.rms_label_barcode_image = False
