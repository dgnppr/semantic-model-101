"""Compile validated plans into SQLite queries."""
import re
from .catalog import identifier as quote
from .expressions import AGGS, formula


def prior(month):
    return str(int(month[:4]) - 1) + month[4:]


def validate(c, p):
    if type(p) is not dict or set(p) != {'metric', 'month', 'group', 'filters', 'yoy'}:
        raise ValueError('조회 요청 필드 오류')
    if not isinstance(p['metric'], str) or p['metric'] not in c.metrics:
        raise ValueError('지표 확인 필요')
    if not isinstance(p['month'], str) or not re.fullmatch(r'[1-9]\d{3}-(0[1-9]|1[0-2])', p['month']):
        raise ValueError('월 형식 오류')
    if type(p['yoy']) is not bool or type(p['filters']) is not dict:
        raise ValueError('비교 또는 필터 오류')
    if c.months and (p['month'] not in c.months or (p['yoy'] and prior(p['month']) not in c.months)):
        raise ValueError('샘플에 조회 월 또는 비교 월이 없습니다.')
    if not isinstance(p['group'], str) or p['group'] not in ['total', *c.values]:
        raise ValueError('분류 확인 필요')
    for key, value in p['filters'].items():
        if key not in c.values or not isinstance(value, str) or value not in c.values[key]:
            raise ValueError('등록되지 않은 필터')


def aggregate(c, name, p, params):
    spec = c.measures[name]
    source = spec.get('source', spec['field'].split('.')[0])
    tables = {source: 't0'}
    joins = []

    def field(ref):
        entity, column = ref.split('.')
        for edge in c.path(source, entity):
            dst = edge['target']
            if dst in tables:
                continue
            alias = tables[dst] = f't{len(tables)}'
            ent = c.entities[dst]
            joins.append(f"JOIN {quote(ent['table'])} {alias} ON "
                         f"{tables[edge['source']]}.{quote(edge['column'])} = {alias}.{quote(ent['key'])}")
        return tables[entity] + '.' + quote(c.entities[entity]['columns'][column])

    def dimension(key):
        return field(c.dims[key]['field'])

    day = dimension(spec['time'])
    conditions = [f"{day} >= :start AND {day} < date(:start, '+1 month')"]
    for predicates in (c.segments[spec['segment']], p['filters']):
        for key, value in predicates.items():
            param = f'p{len(params)}'
            params[param] = c.encode(key, value)
            conditions.append(f'{dimension(key)} = :{param}')
    grouped = p['group'] != 'total'
    bucket = dimension(p['group']) if grouped else "'전체'"
    agg = AGGS[spec['agg']].format(field(spec['field']))
    return (f"SELECT {bucket} AS k, {agg} AS v FROM {quote(c.entities[source]['table'])} t0 "
            + ' '.join(joins) + ' WHERE ' + ' AND '.join(conditions)
            + (' GROUP BY 1' if grouped else ''))


def compile_plan(c, p):
    validate(c, p)
    expression, sources = formula(c, p['metric'])
    params = {'start': p['month'] + '-01'}
    aliases = [f'm{i}' for i in range(len(sources))]
    ctes = [f'{a} AS ({aggregate(c, name, p, params)})' for a, name in zip(aliases, sources)]
    keys = ' UNION '.join(f'SELECT k FROM {a}' for a in aliases)
    joins = ' '.join(f'LEFT JOIN {a} ON {a}.k IS buckets.k' for a in aliases)
    sql = ('WITH ' + ',\n'.join(ctes) + f',\nbuckets AS ({keys})\n'
           + f'SELECT buckets.k, {expression} AS result FROM buckets {joins} ORDER BY 1')
    return sql, params


def execute(db, c, p):
    sql, params = compile_plan(c, p)
    labels = {v: k for k, v in c.values.get(p['group'], {}).items()}
    rows = {labels.get(k, k): v for k, v in db.execute(sql, params)}
    spec = c.metrics[p['metric']]
    result = dict(plan=p, label=spec['label'], unit=spec['unit'], rows=rows, sql=sql, params=params)
    if p['yoy']:
        prev = dict(params, start=prior(params['start']))
        past = {labels.get(k, k): v for k, v in db.execute(sql, prev)}
        result.update(previous_month=prev['start'][:7], previous=past, growth_pct={})
        for key in sorted(rows.keys() | past.keys()):
            base = past.get(key)
            result['growth_pct'][key] = (round(100 * (rows[key] / base - 1), 2)
                                         if base and rows.get(key) is not None else None)
    return result
