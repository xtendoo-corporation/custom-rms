/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { SerialSelectorButton } from "@rms_product_state/js/serial_selector_button/serial_selector_button";

// En Odoo 19 un many2one llega como {id, display_name}; antes era [id, nombre].
const m2oId = (value) => (value && (value.id ?? value[0])) || false;

patch(SerialSelectorButton.prototype, {
    async onClick(ev) {
        const root = this.props.record.model.root;
        // isDirty() espera a los cambios aún no notificados (p. ej. un campo en edición).
        const dirty = root.isDirty ? await root.isDirty() : root.dirty;
        if (root.resId && !dirty) {
            return super.onClick(ev);
        }
        ev.stopPropagation();
        if (this.isHandlingClick) return;
        this.isHandlingClick = true;
        // Al guardar, la lista se vuelve a pintar y este botón se destruye: las llamadas hechas
        // con los servicios del componente (useService) ya no terminarían nunca. Se usan los
        // servicios generales, que siguen vivos.
        const { orm, action: actionService, notification } = this.env.services;
        try {
            const records = root.data.order_line?.records;
            const lines = records?.filter((line) => !line.data.display_type && line.data.product_id);
            const index = lines?.indexOf(this.props.record) ?? -1;
            const productId = m2oId(this.props.record.data.product_id);
            const saved = await root.save();
            if (saved === false) return;
            let lineId = false;
            const uniqueProduct = lines?.filter((line) => m2oId(line.data.product_id) === productId).length === 1;
            if (index >= 0 && productId && uniqueProduct && root.resId) {
                lineId = await orm.call("sale.order", "rms_line_for_selector", [[root.resId], index, productId]);
            }
            if (!lineId) {
                notification.add(
                    "Presupuesto guardado. Pulsa de nuevo el botón de la línea para elegir las series.",
                    { type: "info" }
                );
                return;
            }
            const action = await orm.call("sale.order.line", "action_open_serial_selector", [lineId]);
            actionService.doAction(action, { onClose: () => root.load() });
        } finally {
            this.isHandlingClick = false;
        }
    },
});
