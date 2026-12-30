# -*- coding: utf-8 -*-

# Grupo creado a mano en producción. Solo Administración da de alta clientes
# (decisión de Dirección del 29/12/2026): al instalar, sus usuarios pasan a
# gestionar las solicitudes de alta y, con ello, a poder crear contactos.
ADMINISTRACION_XMLID = 'custom.departamento_administracion'


def post_init_hook(env):
    administracion = env.ref(ADMINISTRACION_XMLID, raise_if_not_found=False)
    if administracion:
        manager = env.ref('rms_partner_request.group_partner_request_manager')
        administracion.implied_ids = [(4, manager.id)]
