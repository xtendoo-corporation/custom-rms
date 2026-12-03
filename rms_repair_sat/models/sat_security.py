"""Control de los niveles SAT también para llamadas RPC y asistentes."""
from odoo import api, models
from odoo.exceptions import AccessError


def _require(env, level):
    if not env.user.has_group('rms_repair_sat.group_sat_' + level):
        raise AccessError('No tienes permiso para realizar esta operación del SAT.')


def _check(records, level):
    # Odoo (repair/sale_order.py) llama a action_repair_cancel / _cancel_draft con un
    # conjunto VACÍO y con sudo al cancelar o modificar CUALQUIER presupuesto: sin esto
    # un comercial no podía cancelar un presupuesto suyo que no tiene nada del SAT.
    if not records or records.env.su:
        return
    _require(records.env, level)


class RepairOrderSecurity(models.Model):
    _inherit = 'repair.order'

    def _rms_check_sat_access(self, level):
        _check(self, level)

    def _rms_readonly_commercial(self):
        # Solo bloquea a un comercial que toca reparaciones él mismo. Odoo escribe en
        # repair.order con sudo (o sobre un conjunto vacío) al cancelar o modificar un
        # presupuesto/albarán: eso no es el comercial editando una reparación.
        if self.env.su:
            return False
        group = self.env.ref('custom.comerciales', raise_if_not_found=False)
        return bool(group and self.env.user in group.all_user_ids and
                    not self.env.user.has_group('rms_repair_sat.group_sat_warehouse') and
                    not self.env.user.has_group('base.group_system'))

    @api.model_create_multi
    def create(self, vals_list):
        if self._rms_readonly_commercial():
            raise AccessError('Los comerciales solo pueden consultar reparaciones.')
        return super().create(vals_list)

    def write(self, vals):
        if self and self._rms_readonly_commercial():
            raise AccessError('Los comerciales solo pueden consultar reparaciones.')
        return super().write(vals)

    def unlink(self):
        if self and self._rms_readonly_commercial():
            raise AccessError('Los comerciales solo pueden consultar reparaciones.')
        return super().unlink()

    def action_rms_register_entry(self):
        _check(self, 'warehouse')
        return super().action_rms_register_entry()

    def action_rms_deliver(self):
        _check(self, 'warehouse')
        return super().action_rms_deliver()

    def action_rms_print_label(self):
        _check(self, 'warehouse')
        return super().action_rms_print_label()

    def action_validate(self):
        _check(self, 'technician')
        return super().action_validate()

    def action_assign(self):
        _check(self, 'technician')
        return super().action_assign()

    def action_unreserve(self):
        _check(self, 'technician')
        return super().action_unreserve()

    def action_repair_cancel(self):
        _check(self, 'technician')
        return super().action_repair_cancel()

    def action_repair_cancel_draft(self):
        _check(self, 'technician')
        return super().action_repair_cancel_draft()

    def action_generate_serial(self):
        _check(self, 'technician')
        return super().action_generate_serial()

    def action_repair_start(self):
        _check(self, 'technician')
        return super().action_repair_start()

    def action_repair_end(self):
        _check(self, 'technician')
        return super().action_repair_end()

    def action_repair_done(self):
        _check(self, 'technician')
        return super().action_repair_done()

    def action_create_sale_order(self):
        _check(self, 'technician')
        return super().action_create_sale_order()

    def action_rms_send_factory(self):
        _check(self, 'technician')
        return super().action_rms_send_factory()

    def action_rms_back_from_factory(self):
        _check(self, 'technician')
        return super().action_rms_back_from_factory()

    def action_rms_swap(self):
        _check(self, 'technician')
        return super().action_rms_swap()

    def action_rms_wait_part(self):
        _check(self, 'technician')
        return super().action_rms_wait_part()

    def action_rms_part_received(self):
        _check(self, 'technician')
        return super().action_rms_part_received()

    def action_rms_add_factory_bill(self):
        _check(self, 'technician')
        return super().action_rms_add_factory_bill()

    def action_rms_add_labour(self):
        _check(self, 'technician')
        return super().action_rms_add_labour()

    def action_rms_send_quote(self):
        _check(self, 'technician')
        return super().action_rms_send_quote()

    def action_rms_reject_quote(self):
        _check(self, 'technician')
        return super().action_rms_reject_quote()

    def action_rms_reapprove(self):
        _check(self, 'technician')
        return super().action_rms_reapprove()

    def action_rms_add_used_alternative(self):
        _check(self, 'technician')
        return super().action_rms_add_used_alternative()

    def action_rms_choose_used(self):
        _check(self, 'technician')
        return super().action_rms_choose_used()

    def action_rms_choose_new(self):
        _check(self, 'technician')
        return super().action_rms_choose_new()


class DisassemblySecurity(models.Model):
    _inherit = 'rms.disassembly'

    def action_done(self):
        _check(self, 'manager')
        return super().action_done()
