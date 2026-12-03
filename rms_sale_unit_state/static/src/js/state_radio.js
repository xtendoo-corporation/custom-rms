/** @odoo-module **/

import { registry } from "@web/core/registry";
import { RadioField, radioField } from "@web/views/fields/radio/radio_field";

// Botones de opción del selector de cajas: «Descontinuado (caja nueva)» solo se
// ofrece cuando el producto de la línea es Descontinuado (campo calculado del asistente).
export class RmsStateRadioField extends RadioField {
    get items() {
        const items = super.items;
        if (this.props.record.data.rms_product_discontinued) {
            return items;
        }
        return items.filter((item) => item[0] !== "discontinued");
    }
}

registry.category("fields").add("rms_state_radio", {
    ...radioField,
    component: RmsStateRadioField,
});
