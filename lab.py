"""A tiny semantic layer. Only repository-owned definitions may contain SQL."""
import argparse
import json
import re
import sqlite3
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
O = json.loads((ROOT / 'ontology.json').read_text())
M = json.loads((ROOT / 'metrics.json').read_text())
MODEL = 'qwen2.5:1.5b'


def database():
    db = sqlite3.connect(':memory:')
    db.executescript((ROOT / 'shop.sql').read_text())
    db.execute('PRAGMA query_only = ON')
    return db


def compile_plan(plan):
    if type(plan) is not dict or set(plan) != {'metric', 'month', 'group'}:
        raise ValueError('요청 형식 오류')
    metric, month, group = (plan[k] for k in ('metric', 'month', 'group'))
    if any(type(x) is not str for x in plan.values()) or metric not in M:
        raise ValueError('등록되지 않은 지표')
    if month not in ('2026-11', '2026-12'):
        raise ValueError('조회 기간 밖')
    if group != 'total' and group not in O['dimensions']:
        raise ValueError('지원하지 않는 분류')
    dim = O['dimensions'].get(group, "'전체'")
    events = f"""SELECT {O['dates']['order']} AS day, {dim} AS bucket, o.won AS amount
FROM orders o WHERE o.kind = :kind"""
    basis = M[metric]['refund_date']
    if basis:
        link = O['refunds']
        if link['relationship'] != 'many_to_one':
            raise ValueError('환불 한 건에 주문 하나가 필요합니다')
        events += f"""
UNION ALL
SELECT {O['dates'][basis]}, {dim}, -r.won
FROM refunds r JOIN orders o ON r.{link['order_key']} = o.{O['orders']['key']}
WHERE o.kind = :kind"""
    select = "bucket, SUM(amount)" if group != 'total' else "'전체', COALESCE(SUM(amount), 0)"
    sql = f"""WITH events AS (
{events}
)
SELECT {select} FROM events
WHERE day >= :start AND day < date(:start, '+1 month')"""
    if group != 'total':
        sql += ' GROUP BY bucket ORDER BY bucket'
    return sql, {'kind': O['orders']['codes']['customer'], 'start': month + '-01'}


def ask(question):
    schema = {'type': 'object', 'properties': {
        'metric': {'enum': list(M) + ['unknown']},
        'month': {'type': 'string'}},
        'required': ['metric', 'month'], 'additionalProperties': False}
    prompt = f"""Select metric from this dictionary: {json.dumps(M, ensure_ascii=False)}
매출 alone or 순매출 without a basis: unknown.
Month YYYY-MM. Return JSON only. Question: {question}"""
    body = dict(model=MODEL, prompt=prompt, format=schema, stream=False,
                options={'temperature': 0, 'seed': 42, 'num_predict': 128})
    req = Request('http://127.0.0.1:11434/api/generate', json.dumps(body).encode(),
                  {'Content-Type': 'application/json'})
    with urlopen(req, timeout=120) as res:
        plan = json.loads(json.load(res)['response'])
    if type(plan) is not dict or set(plan) != {'metric', 'month'}:
        raise ValueError('모델 응답 형식 오류')
    plan['group'] = 'channel' if '채널별' in question else 'total'
    return plan


def check(question, plan):
    # Deliberately narrow Korean vocabulary for this exercise.
    months = re.findall(r'(\d{4})년\s*(\d{1,2})월', question)
    if len(months) != 1 or question.count('월') != 1:
        return '연도와 월을 하나만 지정해 주세요.'
    year, month = months[0]
    if plan.get('month') != f'{year}-{int(month):02}':
        return '모델이 해석한 기간을 확인해 주세요.'
    if not re.fullmatch(r'\s*\d{4}년\s*\d{1,2}월\s*(채널별|전체)?\s*'
                        r'(결제\s*매출|((주문일|환불일)\s*기준\s*)?순?매출)'
                        r'\s*(은|이 얼마야|알려줘|보여줘)?[?？.]?\s*', question):
        return '지원 범위 밖입니다. 예) 2026년 11월 채널별 주문일 기준 순매출은?'
    if plan.get('group') != ('channel' if '채널별' in question else 'total'):
        return '집계 기준을 확인해 주세요.'
    choices = [key for key, spec in M.items() if spec['label'].split()[0] in question]
    if len(choices) != 1 or '매출' not in question:
        return '결제 매출, 주문일 기준 순매출, 환불일 기준 순매출 중 무엇인가요?'
    if choices != [plan.get('metric')]:
        return '질문과 모델이 선택한 지표가 다릅니다.'


def run(db, plan, question=None):
    if question is not None:
        reason = check(question, plan)
        if reason:
            return {'stop': reason}
    sql, params = compile_plan(plan)
    return dict(label=M[plan['metric']]['label'], month=plan['month'], unit=O['unit'],
                sql=sql, params=params, rows=dict(db.execute(sql, params)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request', help='지표 ID 또는 한국어 질문')
    parser.add_argument('--month', default='2026-11')
    parser.add_argument('--group', default='total')
    args = parser.parse_args()
    q = None if args.request in M else args.request
    p = ask(q) if q else dict(metric=args.request, month=args.month, group=args.group)
    print(p)
    result = run(database(), p, q)
    if 'sql' in result:
        print(result.pop('sql'))
    print(result)
