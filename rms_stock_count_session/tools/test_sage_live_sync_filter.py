import datetime as dt
import importlib.util
import pathlib
import re
import unittest

spec = importlib.util.spec_from_file_location('sage_live_sync', pathlib.Path(__file__).with_name('sage_live_sync.py'))
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class FakeSage:
    def __init__(self):
        self.data = {}
        self.schema = {}

    def columns(self, db, table):
        return self.schema.get(table, set())

    def rows(self, sql, params=()):
        assert sql.lstrip().upper().startswith('SELECT')
        match = re.search(r'dbo\.\[?(\w+)\]?', sql, re.I)
        table = match.group(1).lower()
        rows = [r for r in self.data.get(table, []) if r.get('EMPRESA') == params[0]]
        if table in ('stocklotes', 'stocks2'):
            return [{k: r[k] for k in ('ALMACEN', 'ARTICULO', 'U', *(() if table == 'stocks2' else ('LOTE',)))}
                    for r in rows if r['U']]
        if 'PERIODO = ?' in sql:
            rows = [r for r in rows if r['PERIODO'] == params[1]]
        elif 'FECHA < ?' in sql:
            rows = [r for r in rows if params[1] <= r['FECHA'] < params[2]]
        else:
            rows = [r for r in rows if r['FECHA'] >= params[1]]
        if 'UNIDADES > 0' in sql:
            rows = [r for r in rows if r['UNIDADES'] > 0]
        if 'UNIDADES < 0' in sql:
            rows = [r for r in rows if r['UNIDADES'] < 0]
        warehouse = 'ALMDEST' if 'RTRIM(ALMDEST)' in sql else 'ALMACEN'
        return [{'ALMACEN': r[warehouse], 'ARTICULO': r['ARTICULO'], 'LOTE': r['LOTE']} for r in rows]


class StockFilterTest(unittest.TestCase):
    def setUp(self):
        self.sage = FakeSage()
        self.sage.schema = {
            'stocks2': {'EMPRESA', 'ALMACEN', 'ARTICULO', 'FINAL'},
            'ltstini': {'EMPRESA', 'ALMACEN', 'ARTICULO', 'LOTE', 'FECHA', 'UNIDADES'},
            'ltalbco': {'EMPRESA', 'ALMACEN', 'ARTICULO', 'LOTE', 'PERIODO', 'UNIDADES'},
        }
        self.sage.data = {'stocklotes': [], 'stocks2': [], 'ltstini': [], 'ltalbco': []}

    def add_stock(self, article, lot, total=1):
        base = {'EMPRESA': '02', 'ALMACEN': 'AL1', 'ARTICULO': article}
        self.sage.data['stocklotes'].append(dict(base, LOTE=lot, U=1))
        self.sage.data['stocks2'].append(dict(base, U=total))
        return base

    def run_filter(self):
        dropped = []
        rows = sync.stock_rows(self.sage, 'LOTES0FT', '2026FT', '02', {}, dropped)
        return rows, dropped

    def test_zero_stock_axiom(self):
        for lot in range(231, 239):
            self.add_stock('2M-AXI-AX2010A', '%05d' % lot, 0)
        for lot in (70, 71):
            self.add_stock('2M-AXI-SW218XP', '%05d' % lot, 0)
        rows, dropped = self.run_filter()
        self.assertEqual(rows, [])
        self.assertEqual(len(dropped), 10)
        self.assertTrue(all(r['reason'] == 'artículo a 0' for r in dropped))

    def test_opening_stock_in_year(self):
        base = self.add_stock('A', '  abc  ')
        self.sage.data['ltstini'].append(dict(base, LOTE=' ABC ', FECHA=dt.datetime(2026, 1, 1), UNIDADES=1))
        rows, dropped = self.run_filter()
        self.assertEqual([(r['serial'], r['quantity']) for r in rows], [('abc', 1)])
        self.assertEqual(dropped, [])

    def test_purchase_in_year(self):
        base = self.add_stock('B', '123')
        self.sage.data['ltalbco'].append(dict(base, LOTE='123', PERIODO=2026, UNIDADES=1))
        rows, dropped = self.run_filter()
        self.assertEqual(rows[0]['serial'], '123')
        self.assertEqual(dropped, [])

    def test_no_evidence_goes_to_remainder(self):
        self.add_stock('C', '456')
        rows, dropped = self.run_filter()
        self.assertEqual([(r['serial'], r['quantity']) for r in rows], [('', 1)])
        self.assertEqual(dropped[0]['reason'], 'sin respaldo en el año')

    def test_no_serial_unchanged(self):
        self.add_stock('D', 'S/N', 3)
        rows, dropped = self.run_filter()
        self.assertEqual([(r['serial'], r['quantity']) for r in rows], [('', 3)])
        self.assertEqual(dropped, [])


if __name__ == '__main__':
    unittest.main()
