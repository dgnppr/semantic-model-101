import unittest
from lab import database, run
from evaluate import cases


class Shop(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)
        self.plan = dict(metric='paid', month='2026-11', group='total')

    def test_raw_and_fanout(self):
        for source, amount in [('orders', 250000), ('orders JOIN items ON id=order_id', 490000)]:
            self.assertEqual(self.db.execute('SELECT SUM(won) FROM ' + source).fetchone()[0], amount)

    def test_totals(self):
        for metric, nov, dec in [('paid', 240000, 0), ('order_net', 130000, 0),
                                 ('close_net', 150000, -20000)]:
            for month, amount in [('2026-11', nov), ('2026-12', dec)]:
                plan = dict(self.plan, metric=metric, month=month)
                self.assertEqual(run(self.db, plan)['rows'], {'전체': amount})
                grouped = run(self.db, dict(plan, group='channel'))['rows']
                self.assertEqual(sum(grouped.values()), amount)

    def test_channel(self):
        p = dict(self.plan, metric='order_net', group='channel')
        self.assertEqual(run(self.db, p, cases[1][0])['rows'], cases[1][1])

    def test_invalid(self):
        for extra in [dict(sql='select 1'), dict(metric='unknown'), dict(group='items'),
                      dict(month='2026-13')]:
            with self.assertRaises(ValueError):
                run(self.db, dict(self.plan, **extra))

    def test_stop_before_sql(self):
        for question, _ in cases[2:]:
            self.assertIn('stop', run(None, self.plan, question))
        self.assertIn('stop', run(None, dict(self.plan, month='2026-12'), cases[0][0]))
