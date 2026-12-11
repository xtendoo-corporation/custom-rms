def post_init_hook(env):
    """Deja el grupo Dirección con los gestores de ventas actuales (solo al instalar)."""
    group = env.ref('rms_unit_composition.group_unit_composition_manager')
    sale_managers = env.ref('sales_team.group_sale_manager').user_ids.filtered(
        lambda u: not u.share and u.active
    )
    if sale_managers and not group.user_ids:
        group.write({'user_ids': [(4, user.id) for user in sale_managers]})
