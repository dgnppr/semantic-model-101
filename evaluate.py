import json
from lab import ask, database, run, MODEL

cases = [
    ('2026년 11월 결제 매출은?', {'전체': 240000}),
    ('2026년 11월 채널별 주문일 기준 순매출은?', {'검색': 50000, '직접': 80000}),
    ('2026년 11월 환불일 기준 순매출은?', {'전체': 150000}),
    ('2026년 12월 환불일 기준 순매출은?', {'전체': -20000}),
    ('2026년 11월 매출은?', '중단'),
    ('2026년 11월 상품별 결제 매출은?', '중단'),
    ('2026년 11월 검색 채널만 결제 매출은?', '중단')
]
if __name__ == '__main__':
    db = database()
    for question, expected in cases:
        plan = ask(question)
        result = run(db, plan, question)
        actual = result.get('rows', '중단')
        print(json.dumps(dict(model=MODEL, question=question, plan=plan, expected=expected,
                              actual=actual, reason=result.get('stop'), ok=expected == actual),
                         ensure_ascii=False), flush=True)
