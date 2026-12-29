"""Compile validated plans. Only arithmetic over known measures is allowed."""
import ast
import re
from collections import Counter

OPS = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/'}
AGGS = {'sum': 'SUM({})', 'count_distinct': 'COUNT(DISTINCT {})',
        'count': 'COUNT({})', 'avg': 'AVG({})'}


def units(text):
    """Compare products and ratios by powers of their base units."""
    if not isinstance(text, str) or not re.fullmatch(r'\w+(?:[*/]\w+)*', text):
        raise ValueError(f'단위 형식 오류: {text}')
    result = Counter()
    for op, symbol in re.findall(r'([*/]?)(\w+)', text):
        if symbol != '1':
            result[symbol] += -1 if op == '/' else 1
    return Counter({k: v for k, v in result.items() if v})


def formula(c, metric):
    sources = []

    def expand(node, stack):
        if isinstance(node, ast.Name):
            name = node.id
            if name in c.measures:
                if name not in sources:
                    sources.append(name)
                alias = 'm' + str(sources.index(name))
                sql = alias + '.v' if c.measures[name]['agg'] == 'avg' else f'COALESCE({alias}.v,0)'
                return sql, units(c.measures[name].get('unit'))
            if name in stack or name not in c.metrics:
                raise ValueError(f'순환 또는 미등록 지표 {name}')
            try:
                expr = ast.parse(c.metrics[name]['expression'], mode='eval')
            except (SyntaxError, TypeError, KeyError) as exc:
                raise ValueError(f'{name} 수식 오류') from exc
            sql, unit = expand(expr.body, stack | {name})
            if dict(unit) != dict(units(c.metrics[name].get('unit'))):
                raise ValueError(f'{name} 계산 결과와 선언 단위 불일치')
            return sql, unit
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            a, left = expand(node.left, stack)
            b, right = expand(node.right, stack)
            op = OPS[type(node.op)]
            if op in ('+', '-') and dict(left) != dict(right):
                raise ValueError('덧셈과 뺄셈은 같은 단위끼리만 가능합니다.')
            if op == '*':
                left.update(right)
            if op == '/':
                left.subtract(right)
            sql = f'(1.0 * {a} / NULLIF({b},0))' if op == '/' else f'({a} {op} {b})'
            return sql, Counter({k: v for k, v in left.items() if v})
        raise ValueError('허용하지 않는 수식')
    sql, _ = expand(ast.Name(id=metric), set())
    return sql, sources
