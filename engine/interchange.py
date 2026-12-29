"""A deliberately limited Apache Ossie export and a logical agent catalog."""
from .expressions import AGGS


def agent_context(c, entries):
    metrics = {}
    for key, spec in entries.items():
        dates = sorted({c.dims[c.measures[m]['time']]['label'] for m in spec['measures']})
        metrics[key] = dict(label=spec['label'], aliases=spec.get('aliases', []),
                            definition=spec['definition'], unit=spec['unit'], dates=dates)
    return dict(metrics=metrics, dimensions={
        k: dict(label=c.dims[k]['label'], aliases=c.dims[k].get('aliases', []),
                values=list(values)) for k, values in c.values.items()})


def ossie(c, entries, domain):
    datasets, relationships, metrics, excluded = [], [], [], {}
    dates = {d['field'] for d in c.dims.values() if d.get('type') == 'date'}
    def logical(entity, physical):
        return next(k for k, v in c.entities[entity]['columns'].items() if v == physical)
    for entity, mapping in c.entities.items():
        fields = []
        for name, column in mapping['columns'].items():
            field = dict(name=name, expression={'sql': column})
            if entity + '.' + name in dates:
                field['dimension'] = {'is_time': True}
            fields.append(field)
        datasets.append(dict(name=entity, source=mapping['table'], fields=fields,
                             primary_key=[logical(entity, mapping['key'])], description=mapping['grain']))
    for edge in c.edges:
        src, dst = edge['source'], edge['target']
        fk = logical(src, edge['column'])
        relationships.append({'name': f'{src}_{fk}_{dst}', 'from': src, 'to': dst,
                              'from_columns': [fk], 'to_columns': [logical(dst, c.entities[dst]['key'])],
                              'cardinality': 'ManyToOne'})
    for key, spec in entries.items():
        m = c.measures.get(spec['expression'])
        if not m:
            excluded[key] = '파생 지표는 집계 순서 검증 필요'
            continue
        entity = m['field'].split('.')[0]
        date = c.dims[m['time']]['field']
        segment = c.segments[m['segment']]
        refs = [date] + [c.dims[k]['field'] for k in segment]
        if m.get('source', entity) != entity or any(not r.startswith(entity + '.') for r in refs):
            excluded[key] = '테이블 간 집계 경로 검증 필요'
            continue
        conditions = []
        for dim, value in segment.items():
            literal = str(c.encode(dim, value)).replace("'", "''")
            conditions.append(f"{c.dims[dim]['field']} = '{literal}'")
        expr = m['field']
        if conditions:
            expr = f"CASE WHEN {' AND '.join(conditions)} THEN {expr} END"
        metrics.append(dict(name=key, display_name=spec['label'], description=spec['definition'],
                            expression={'sql': AGGS[m['agg']].format(expr)},
                            ai_context={'synonyms': spec.get('aliases', []),
                                        'instructions': f"기간 필터: {date}, 단위: {spec['unit']}"}))
    doc = dict(version='0.3.0.dev0', name=domain, datasets=datasets, relationships=relationships)
    if metrics:
        doc['metrics'] = metrics
    return doc, excluded
