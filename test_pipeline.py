import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml
from engine.catalog import ROOT, Catalog, database
from llm.interpreter import interpret
from evaluate import TODAY
from pipeline import build, run, require_registered


class PipelineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ('ontology', 'semantic', 'glossary', 'data', 'governance'):
            shutil.copytree(ROOT / folder, self.root / folder)
        (self.root / 'governance/decisions.yaml').write_text('{}')

    def change(self, rel, old, new):
        path = self.root / rel
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def approve(self, *keys, reviewer='test-reviewer'):
        pending = build(self.root)['review']
        decisions = {key: dict(revision=pending[key]['revision'], reviewer=reviewer,
                               reason='단위 테스트용 검토 기록') for key in keys}
        (self.root / 'governance/decisions.yaml').write_text(yaml.safe_dump(decisions))

    def test_routes(self):
        run(self.root)
        registry = json.loads((self.root / 'build/registry.json').read_text())
        self.assertTrue({'requested_amount', 'transfer_count'} <= registry.keys())
        self.assertNotIn('completed_amount', registry)
        pending = build(self.root)['review']
        self.assertEqual(pending['customer_count']['conflicts'][0]['domain'], 'customer_analytics')
        self.assertEqual(pending['per_customer']['blocked_by'], ['completed_amount', 'customer_count'])

    def test_review_and_dependency_change(self):
        self.approve('completed_amount', 'customer_count')
        released = build(self.root)
        self.assertFalse(released['review'])
        self.assertEqual(released['registry']['completed_amount']['status'], 'certified')
        self.change('glossary/model.yaml', '완료 이체액]', '완료 이체액, 수정한 별칭]')
        pending = build(self.root)['review']
        self.assertTrue({'completed_amount', 'per_customer'} <= pending.keys())
        self.assertNotIn('customer_count', pending)
        self.assertIn('검토 이후 정의 변경', pending['completed_amount']['reasons'])

    def test_invalid_reviewer(self):
        self.approve('customer_count', reviewer='transfer-analytics')
        with self.assertRaisesRegex(ValueError, '검토자'):
            build(self.root)

    def test_approval_cannot_skip_dependency(self):
        self.approve('per_customer')
        self.assertIn('per_customer', build(self.root)['review'])

    def test_wrong_date_stops_release(self):
        run(self.root)
        self.change('semantic/model.yaml', 'time: completed', 'time: requested')
        with self.assertRaisesRegex(ValueError, '기대'):
            run(self.root)
        self.assertFalse((self.root / 'build/registry.json').exists())

    def test_missing_case(self):
        self.change('governance/checks.yaml', 'metric: transfer_count', 'metric: customer_count')
        self.change('governance/checks.yaml', '전체: 5}', '전체: 3}')
        with self.assertRaisesRegex(ValueError, '기대값 누락'):
            build(self.root)

    def test_physical_rename(self):
        self.change('data/bank.sql', 'customer_id', 'client_key')
        with self.assertRaisesRegex(ValueError, '물리 컬럼'):
            build(self.root)
        self.change('ontology/model.yaml', 'customer_id: customer_id', 'customer_id: client_key')
        query = build(self.root)['queries']['unique']
        self.assertIn('client_key', query['sql'])
        self.assertEqual(query['rows'], {'전체': 3})

    def test_consumer(self):
        run(self.root)
        self.assertEqual(require_registered('transfer_count', self.root)['status'], 'registered')
        with self.assertRaisesRegex(ValueError, '검토 대기'):
            require_registered('completed_amount', self.root)
        self.change('glossary/model.yaml', '이체 완료 건수', '완료 건수')
        with self.assertRaisesRegex(ValueError, '갱신 필요'):
            require_registered('transfer_count', self.root)

    def test_exported_amounts(self):
        bundle = build(self.root)
        db = database(self.root)
        self.addCleanup(db.close)
        doc = bundle['ossie']
        self.assertEqual(db.execute("SELECT COUNT(*) FROM transfers WHERE requested_on >= "
                                    "'2026-11-01' AND requested_on < '2026-12-01'").fetchone()[0], 7)
        expressions = {m['name']: m['expression']['sql'] for m in doc['metrics']}
        self.assertNotIn('completed_amount', expressions)
        for key, date, value in [('transfer_count', 'completed_on', 5),
                                 ('requested_amount', 'requested_on', 540000)]:
            sql = (f"SELECT {expressions[key]} FROM transfers AS transfer "
                   f"WHERE {date} >= '2026-11-01' AND {date} < '2026-12-01'")
            self.assertEqual(db.execute(sql).fetchone()[0], value)
        self.approve('completed_amount', 'customer_count')
        released = build(self.root)
        self.assertIn('customer_count', released['excluded'])
        self.assertIn('per_customer', released['excluded'])

    def test_grounded_candidates(self):
        context = build(self.root)['agent']
        db = database(self.root)
        self.addCleanup(db.close)
        c = Catalog(db, self.root)
        with self.assertRaisesRegex(ValueError, '등록된 지표'):
            interpret(c, '지난달 이체 고객 수', TODAY, lambda *_: self.fail(), grounding=context)

        def model(prompt, schema):
            self.assertNotIn('customer_count', prompt)
            self.assertNotIn('customer_count', schema['properties']['metric']['enum'])
            self.assertNotIn('customer_id', prompt)
            return dict(metric='transfer_count', month='2026-11', group='total', filters={}, yoy=False)
        self.assertEqual(interpret(c, '지난달 이체 완료 건수', TODAY, model,
                                   grounding=context)['metric'], 'transfer_count')
