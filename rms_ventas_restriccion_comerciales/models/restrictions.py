# -*- coding: utf-8 -*-

import ast
import json

GROUP_COMERCIALES = 'custom.comerciales'
GROUP_PRICELIST = 'rms_ventas_restriccion_comerciales.group_comerciales_pricelist'
GROUP_QUOTATION_FULL_EDIT = 'rms_ventas_restriccion_comerciales.group_comerciales_quotation_full_edit'
GROUP_ALL_CUSTOMERS = 'rms_ventas_restriccion_comerciales.group_comerciales_all_customers'
GROUP_CREATE_CONTACTS = 'rms_ventas_restriccion_comerciales.group_comerciales_create_contacts'

CREATE_CONTACTS_ERROR = 'No puedes crear contactos. Pide el alta con una Solicitud de alta de cliente.'


def _is_restricted(env, allowed_group):
    user = env.user
    return bool(env.ref(GROUP_COMERCIALES, raise_if_not_found=False)) and (
        user.has_group(GROUP_COMERCIALES) and not user.has_group(allowed_group)
    )


def is_comercial(env):
    """El usuario pertenece al grupo Comerciales."""
    return bool(env.ref(GROUP_COMERCIALES, raise_if_not_found=False)) and env.user.has_group(GROUP_COMERCIALES)


def only_own_customers(env):
    """El usuario es comercial y solo puede hacer presupuestos a sus clientes."""
    return _is_restricted(env, GROUP_ALL_CUSTOMERS)


def own_customer_user_ids(env):
    """El usuario y los comerciales cuyos clientes lleva también."""
    user = env.user
    return [user.id] + user.sudo().rms_shared_customer_user_ids.ids


def own_customers_domain(env):
    """Clientes cuyo comercial asignado (Vendedor) es el usuario o uno de los
    comerciales cuyos clientes lleva también, directamente o a través de su
    empresa."""
    user_ids = own_customer_user_ids(env)
    return ['|', ('user_id', 'in', user_ids), ('commercial_partner_id.user_id', 'in', user_ids)]


def cannot_create_contacts(env):
    """El usuario es comercial y no puede crear contactos (ni empresas, ni
    personas de contacto, ni direcciones): los pide con una solicitud de alta.
    Si el grupo «Puede crear contactos» aún no existe en la base (código nuevo
    cargado sin actualizar el módulo, p. ej. producción al reiniciar tras
    instalarlo solo en el sandbox), no se restringe nada."""
    if not env.ref(GROUP_CREATE_CONTACTS, raise_if_not_found=False):
        return False
    return _is_restricted(env, GROUP_CREATE_CONTACTS)


def hide_pricelists(env):
    """El usuario es comercial y no tiene permiso para ver listas de precios."""
    return _is_restricted(env, GROUP_PRICELIST)


def lock_prices_and_taxes(env):
    """El usuario es comercial y no puede cambiar precios, descuentos ni impuestos."""
    return _is_restricted(env, GROUP_QUOTATION_FULL_EDIT)


def readable_suggested_recipients(env, suggested):
    """Quita de los destinatarios sugeridos del chatter los contactos que el
    usuario no puede leer (calculados con sudo)."""
    partner_ids = {
        recipient['partner_id']
        for recipients in suggested.values() for recipient in recipients
        if recipient.get('partner_id')
    }
    readable = set(env['res.partner'].browse(partner_ids)._filtered_access('read').ids)
    return {
        res_id: [r for r in recipients if not r.get('partner_id') or r['partner_id'] in readable]
        for res_id, recipients in suggested.items()
    }


def restrict_partner_dropdown(model, arch):
    """En el desplegable de cliente (partner_id) del formulario solo aparecen
    los clientes propios del usuario. Conserva el dominio que ya tuviera."""
    field = model._fields['partner_id']
    terms = ["('rms_is_own_customer', '=', True)"]
    if field.check_company:
        terms.append("('company_id', 'in', (False, company_id))")
    for node in arch.xpath("//field[@name='partner_id'][not(ancestor::field)]"):
        domain = node.get('domain') or field.domain
        if isinstance(domain, list):
            domain = repr(domain)
        domain = domain.strip() if isinstance(domain, str) else ''
        if _is_list_literal(domain):
            rest = domain[1:-1].strip()
            node.set('domain', '[%s]' % ', '.join(terms + [rest] if rest else terms))
        elif domain:
            # Expresión (p. ej. «[...] + ([...] if x else [])» en el alta
            # rápida de oportunidades): se concatena tal cual.
            node.set('domain', '[%s] + (%s)' % (', '.join(terms), domain))
        else:
            node.set('domain', '[%s]' % ', '.join(terms))


def _is_list_literal(domain):
    """El dominio es una única lista «[...]», no una expresión."""
    try:
        return isinstance(ast.parse(domain, mode='eval').body, ast.List)
    except SyntaxError:
        return False


def _parse_options(options):
    """Opciones de un campo de la vista como diccionario, o None si no se
    pueden interpretar (se dejan como están: el servidor bloquea igualmente)."""
    if not options or not options.strip():
        return {}
    for parse in (ast.literal_eval, json.loads):
        try:
            value = parse(options)
        except (ValueError, SyntaxError):
            continue
        return value if isinstance(value, dict) else None
    return None


def no_create_partner_fields(model, arch):
    """Quita «Crear…» y «Crear y editar…» de todos los campos de la vista que
    apuntan a contactos (también en las sublistas y subformularios)."""
    env = model.env
    for node in arch.iter('field'):
        node_model = model
        # Campos dentro de una subvista: pertenecen al modelo relacionado.
        for ancestor in reversed([a for a in node.iterancestors('field')]):
            field = node_model._fields.get(ancestor.get('name'))
            node_model = env[field.comodel_name] if field is not None and field.comodel_name else None
            if node_model is None:
                break
        if node_model is None:
            continue
        field = node_model._fields.get(node.get('name'))
        if field is None or field.comodel_name != 'res.partner' or field.type not in ('many2one', 'many2many'):
            continue
        options = _parse_options(node.get('options'))
        if options is None:
            continue
        options.update(no_create=True, no_quick_create=True, no_create_edit=True)
        node.set('options', repr(options))
