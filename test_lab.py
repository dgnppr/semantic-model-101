import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.catalog import ROOT, Catalog, database
from engine.compiler import execute
from evaluate import TODAY, CASES
from llm.interpreter import interpret


class BankTest(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)
        self.c = Catalog(self.db)
        self.p = dict(metric='completed_amount', month='2026-11', group='total', filters={}, yoy=False)

    def query(self, **kwargs):
        return execute(self.db, self.c, dict(self.p, **kwargs))

    def test_time_basis(self):
        self.assertEqual(self.query()['rows'], {'전체': 550000})
        self.assertEqual(self.query(metric='requested_amount')['rows'], {'전체': 540000})
        self.assertEqual(self.query(month='2026-12')['rows'], {'전체': 90000})
        self.assertEqual(self.query(metric='transfer_count')['rows'], {'전체': 5})

    def test_distinct(self):
        self.assertEqual(self.query(metric='customer_count', group='branch')['rows'], {'B001': 2, 'B002': 2})
        self.assertEqual(self.query(metric='customer_count')['rows'], {'전체': 3})

    def test_ratio(self):
        self.assertAlmostEqual(self.query(metric='per_customer')['rows']['전체'], 550000 / 3)
        self.assertEqual(self.query(metric='per_customer', filters={'branch':'B002'},
                                    month='2026-12')['rows'], {'전체': None})

    def test_yoy(self):
        r = self.query(group='branch', yoy=True)
        self.assertEqual(r['rows'], CASES[0][1])
        self.assertEqual(r['previous'], {'B001': 250000, 'B002': 100000})
        self.assertEqual(r['growth_pct'], {'B001': 40, 'B002': 100})

    def test_channel(self):
        r = self.query(group='branch', filters={'channel': '모바일'})
        self.assertEqual(r['rows'], {'B001': 300000, 'B002': 80000})
        self.assertIn('M', r['params'].values())
        self.assertNotIn("'M'", r['sql'])

    def test_paths(self):
        with self.assertRaisesRegex(ValueError, '경로'):
            self.c.path('branch', 'transfer')
        self.c.edges.append(self.c.edges[0])
        with self.assertRaisesRegex(ValueError, '경로'):
            self.query(group='branch')

    def test_bad_request(self):
        for extra in [dict(sql='select 1'), dict(group='status'), dict(month='2026-13'),
                      dict(month='2026-12', yoy=True), dict(filters={'branch': 'B999'}),
                      dict(filters={'status': '실패'})]:
            with self.assertRaises(ValueError):
                self.query(**extra)

    def test_bad_expression(self):
        for expr in ['completed_amount', 'missing', 'sum(amount)']:
            self.c.metrics['completed_amount']['expression'] = expr
            with self.assertRaises(ValueError):
                self.query()

    def test_retry(self):
        p = dict(self.p, metric='requested_amount')
        output = iter([dict(p, group='branch'), p])
        trace = []
        self.assertEqual(interpret(self.c, CASES[1][0], TODAY, lambda *_: next(output), trace), p)
        self.assertEqual(len(trace), 2)

    def test_clarify(self):
        with self.assertRaisesRegex(ValueError, '어떤 기준'):
            interpret(self.c, '지난달 이체 금액은?', TODAY, lambda *_: self.fail())
        with self.assertRaisesRegex(ValueError, '지표를 선택'):
            self.c.resolve('metrics', '이체금액')

    def test_lost_constraint(self):
        with self.assertRaisesRegex(ValueError, '불일치'):
            interpret(self.c, CASES[0][0], TODAY, lambda *_: self.p)

    def test_glossary(self):
        self.assertEqual(self.c.resolve('dimensions', '지점'), 'branch')
        self.assertEqual(self.c.resolve('metrics', '완료 이체액'), 'completed_amount')

    def copy_models(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for folder in ['ontology', 'semantic', 'glossary']:
            shutil.copytree(ROOT / folder, root / folder)
        return root

    def test_dictionary_collision(self):
        root = self.copy_models()
        path = root / 'glossary/model.yaml'
        path.write_text(path.read_text().replace('완료 이체액', '요청 이체액'))
        with self.assertRaisesRegex(ValueError, '용어 중복'):
            Catalog(self.db, root)

    def test_new_metric(self):
        root = self.copy_models()
        for folder, definition in [
            ('glossary', '{label: 건당 이체 금액, definition: 완료 금액을 완료 건수로 나눈 값}'),
            ('semantic', '{expression: completed_amount / transfer_count, unit: 원/건}')]:
            path = root / folder / 'model.yaml'
            if 'per_transfer' in self.c.metrics:
                continue
            path.write_text(path.read_text().replace('metrics:\n', f'metrics:\n  per_transfer: {definition}\n'))
        self.c = Catalog(self.db, root)
        self.assertEqual(self.query(metric='per_transfer')['rows'], {'전체': 110000})

    def assert_invalid_model(self, folder, old, new, error):
        root = self.copy_models()
        path = root / folder / 'model.yaml'
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1))
        with self.assertRaisesRegex(ValueError, error):
            Catalog(self.db, root)

    def test_duplicate_metric(self):
        self.assert_invalid_model('semantic', 'metrics:', 'metrics:\n  completed_amount: {expression: requests, unit: 원}', '중복 키')

    def test_invalid_time_dimension(self):
        self.assert_invalid_model('semantic', 'time: completed', 'time: channel', '날짜 차원')
        self.assert_invalid_model('semantic', 'transfer.completed_on', 'transfer.channel', '날짜 형식')

    def test_invalid_measure_references(self):
        for old, new, error in [('agg: sum', 'agg: total', '집계 함수'),
                                ('segment: success', 'segment: missing', '등록되지 않은 조건'),
                                ('source: transfer', 'source: branch', '경로')]:
            with self.subTest(new=new):
                self.assert_invalid_model('semantic', old, new, error)

    def test_incompatible_units(self):
        for expr in ['amount + transactions', 'amount - customers']:
            self.assert_invalid_model('semantic', 'expression: amount,', f'expression: {expr},', '같은 단위')
        self.assert_invalid_model('semantic', 'unit: 원/명', 'unit: 원/건', '단위 불일치')

    def test_cyclic_or_unused_metric(self):
        self.assert_invalid_model('semantic', 'expression: requests', 'expression: requested_amount', '순환')
        self.assert_invalid_model('semantic', 'expression: requests', 'expression: missing', '미등록')

    def test_code_coverage(self):
        self.assert_invalid_model('ontology', '완료: C', '완료: Z', '미등록 코드')
        self.assert_invalid_model('ontology', '완료: C', '완료: F', '코드값 중복')

    def test_group_synonyms(self):
        plan = dict(self.p, group='channel')
        for label in ['이체 채널', '채널']:
            question = f'지난달 {label}별 이체 완료 금액은?'
            self.assertEqual(interpret(self.c, question, TODAY, lambda *_: plan), plan)
