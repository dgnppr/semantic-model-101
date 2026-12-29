import datetime as dt
import json
from engine.catalog import database, Catalog
from engine.compiler import execute
from llm.interpreter import interpret, MODEL

TODAY = dt.date(2026, 12, 15)
CASES = [
    ('지난달 지점별 이체 완료 금액을 전년 동월 대비 보여줘', {'B001': 350000, 'B002': 200000}),
    ('2026년 11월 이체 요청 금액은?', {'전체': 540000}),
    ('지난달 채널별 이체 완료 금액은?', {'모바일': 380000, '인터넷': 170000}),
    ('지난달 이체 완료 건수는?', {'전체': 5}),
    ('이번 달 이체 완료 금액은?', {'전체': 90000}),
    ('지난달 이체 고객 수는?', {'전체': 3}),
    ('지난달 모바일 이체 완료 금액은?', {'전체': 380000}),
    ('지난달 이체 채널별 이체 완료 금액은?', {'모바일': 380000, '인터넷': 170000}),
    ('지난달 이체 금액은?', '어떤 기준'),
    ('지난달 지역별 이체액은?', '어떤 기준'),
    ('지난달 모바일 빼고 이체 완료 금액', '지원하지 않는'),
]

def evaluate():
    db = database()
    c = Catalog(db)
    passed = True
    for q, target in CASES:
        record = dict(model=MODEL, today=str(TODAY), question=q, expected=target)
        try:
            record['attempts'] = []
            plan = interpret(c, q, TODAY, trace=record['attempts'])
            record['plan'] = plan
            result = execute(db, c, plan)
            record['actual'] = result['rows']
            record['ok'] = target == result['rows']
            if '전년' in q:
                record['growth'] = result.get('growth_pct')
                record['ok'] &= record['growth'] == {'B001': 40, 'B002': 100}
        except ValueError as e:
            record.update(stop=str(e), ok=isinstance(target, str) and target in str(e))
        passed &= record['ok']
        print(json.dumps(record, ensure_ascii=False), flush=True)
    db.close()
    return passed


if __name__ == '__main__':
    raise SystemExit(0 if evaluate() else 1)
