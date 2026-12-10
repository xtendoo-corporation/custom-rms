import logging

_logger = logging.getLogger(__name__)

# xmlid del producto -> código de la cuenta de gasto (tabla de contabilidad, 9-dic-2026)
ACCOUNTS = {
    'product_landed_aranceles': '600000100',
    'product_landed_transportes': '600000200',
    'product_landed_plastico': '600000300',
}


def post_init_hook(env):
    """Producto compartido entre compañías: asigna a cada uno la cuenta de gasto
    de cada compañía donde esa cuenta existe. Nunca crea cuentas: si falta,
    avisa y deja el producto sin tocar. No pisa una cuenta puesta a mano."""
    for xmlid, code in ACCOUNTS.items():
        tmpl = env.ref('rms_landed_cost_products.%s' % xmlid, raise_if_not_found=False)
        if not tmpl:
            continue
        for company in tmpl.company_id or env['res.company'].search([]):
            account = env['account.account'].with_company(company).search(
                [('code', '=', code), ('company_ids', 'in', company.id)], limit=1)
            if not account:
                _logger.warning(
                    'Cuenta %s no existe en %s: el producto %s queda sin cuenta propia.',
                    code, company.name, tmpl.name)
                continue
            tmpl_co = tmpl.with_company(company)
            if not tmpl_co.property_account_expense_id:
                tmpl_co.property_account_expense_id = account
