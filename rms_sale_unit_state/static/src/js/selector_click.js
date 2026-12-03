/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { SerialSelectorButton } from "@rms_product_state/js/serial_selector_button/serial_selector_button";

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
        try {
            const records = root.data.order_line?.records;
            const lines = records?.filter((line) => !line.data.display_type && line.data.product_id);
            const index = lines?.indexOf(this.props.record) ?? -1;
            const productId = this.props.record.data.product_id?.[0];
            const saved = await root.save();
            if (saved === false) return;
            let lineId = false;
            const uniqueProduct = lines?.filter((line) => line.data.product_id?.[0] === productId).length === 1;
            if (index >= 0 && productId && uniqueProduct && root.resId) {
                lineId = await this.orm.call("sale.order", "rms_line_for_selector", [[root.resId], index, productId]);
            }
            if (!lineId) {
                this.notification.add(
                    "Presupuesto guardado. Pulsa de nuevo el botón de la línea para elegir las series.",
                    { type: "info" }
                );
                return;
            }
            const action = await this.orm.call("sale.order.line", "action_open_serial_selector", [lineId]);
            this.action.doAction(action, { onClose: () => root.load() });
        } finally {
            this.isHandlingClick = false;
        }
    },
});
