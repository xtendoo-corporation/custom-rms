from odoo.tests import TransactionCase, new_test_user


class CompositionCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        # Estas pruebas presupuestan unidades de 2ª mano sueltas: desactiva la restricción de rms_product_state.
        env['ir.config_parameter'].set_param('rms_product_state.second_hand_only_in_pack', False)
        cls.company = env.company
        cls.state_new = env.ref('rms_product_state.state_new')
        cls.state_demo = env.ref('rms_product_state.state_demo')
        cls.state_ex_demo = env.ref('rms_product_state.state_ex_demo')
        cls.state_second = env.ref('rms_product_state.state_second_hand')

        Product = env['product.product']
        base = {'tracking': 'serial', 'is_storable': True}
        cls.p_desk = Product.create(dict(base, name='Mesa DiGiCo Quantum', default_code='Q326'))
        cls.p_waves = Product.create(dict(
            base, name='Tarjeta DMI Waves', rms_component_label='Waves'))
        cls.p_optic = Product.create(dict(
            base, name='Tarjeta óptica HMA', default_code='HMA'))
        cls.p_fc = Product.create(dict(
            base, name='Flight case Quantum 326', rms_component_label='FC'))
        cls.p_cable = Product.create({'name': 'Cable XLR', 'type': 'consu'})

        cls.manager = new_test_user(
            env, login='comp_manager',
            groups='base.group_user,stock.group_stock_user,sales_team.group_sale_salesman,'
                   'rms_unit_composition.group_unit_composition_manager')
        cls.salesman = new_test_user(
            env, login='comp_salesman',
            groups='base.group_user,stock.group_stock_user,sales_team.group_sale_salesman')
        cls.partner = env['res.partner'].create({'name': 'Cliente de prueba'})

    @classmethod
    def _lot(cls, product, name, state=None, price=0.0):
        return cls.env['stock.lot'].create({
            'name': name, 'product_id': product.id, 'company_id': cls.company.id,
            'product_state_id': (state or cls.state_second).id, 'custom_price': price,
        })

    def _add(self, container, product, kind='inside', lot=None, serial=None,
             origin='added', user=None):
        wiz = self.env['rms.unit.component.add.wizard'].with_user(user or self.manager).create({
            'container_lot_id': container.id, 'product_id': product.id, 'kind': kind,
            'lot_id': lot.id if lot else False, 'serial_name': serial, 'origin': origin,
        })
        wiz.action_confirm()
        return container.component_history_ids.sorted('id')[-1]
