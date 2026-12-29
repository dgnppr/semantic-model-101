"""Local inference and evidence checks; no database rows go to the model."""
import datetime as dt
import json
import re
from urllib.request import Request, urlopen

MODEL = 'qwen2.5:1.5b'


def generate(prompt, schema):
    body = dict(model=MODEL, prompt=prompt, format=schema, stream=False,
                options={'temperature': 0, 'seed': 42, 'num_predict': 256})
    req = Request('http://127.0.0.1:11434/api/generate', json.dumps(body).encode(),
                  {'Content-Type': 'application/json'})
    with urlopen(req, timeout=120) as response:
        return json.loads(json.load(response)['response'])


def terms(spec):
    return [spec['label'], *spec.get('aliases', [])]


def month_of(text, today):
    months = re.findall(r'(\d{4})년\s*(\d{1,2})월', text)
    dates = [f'{y}-{int(m):02}' for y, m in months]
    if '지난달' in text:
        dates.append((today.replace(day=1) - dt.timedelta(days=1)).isoformat()[:7])
    if '이번달' in text.replace(' ', ''):
        dates.append(today.isoformat()[:7])
    if len(dates) != 1 or text.count('월') - text.count('동월') != len(months):
        raise ValueError('조회할 한 달을 지정해 주세요.')
    return dates[0]


def interpret(c, question, today, call=generate, trace=None, grounding=None):
    month = month_of(question, today)
    text = question.replace(' ', '')
    hits = [(len(word), key) for key, spec in c.metrics.items()
            for t in terms(spec) for word in [t.replace(' ', '')] if word in text]
    choices = sorted({k for n, k in hits if n == max(x[0] for x in hits)})
    if len(choices) > 1:
        raise ValueError('지표를 하나만 선택해 주세요.')
    if not choices:
        for word in sorted(c.ambiguities, key=len, reverse=True):
            if word.replace(' ', '') in text:
                names = [c.metrics[k]['label'] for k in c.ambiguities[word]]
                raise ValueError('어떤 기준인가요? ' + ' / '.join(names))
    allowed = grounding['metrics'] if grounding is not None else c.metrics
    if not allowed or any(k not in allowed for k in choices):
        raise ValueError('등록된 지표만 조회할 수 있습니다.')
    groups, filters = [], {}
    rest = text
    for key, values in c.values.items():
        labels = sorted((v.replace(' ', '') for v in terms(c.dims[key])), key=len, reverse=True)
        for label in labels:
            if label + '별' in rest:
                groups.append(key)
                rest = rest.replace(label + '별', '')
                break
        for value in values:
            if value in text:
                if key in filters:
                    raise ValueError('한 분류에서 값 하나만 선택해 주세요.')
                filters[key] = value
                rest = rest.replace(value, '')
    if len(groups) > 1 or '별' in rest or re.search('제외|빼고|말고|아닌|또는|상위|하위|지난주|어제', rest):
        raise ValueError('지원하지 않는 분류 또는 조건입니다.')
    group = groups[0] if groups else 'total'
    yoy = any(s in text for s in ('전년동월', '작년같은달', '전년대비'))
    if '대비' in text and not yoy:
        raise ValueError('전년 동월 비교만 지원합니다.')
    # Limit generated slots to grounded candidates. Model can explicitly abstain.
    units = {m['unit'] for m in c.metrics.values() if '몇' + m['unit'] in text}
    candidates = [k for k in choices or allowed if not units or c.metrics[k]['unit'] in units]
    if not candidates:
        raise ValueError('지표와 단위가 일치하지 않습니다.')
    # Leave unknown words visible instead of silently discarding a possible filter.
    residual = re.sub(r'\d{4}년\d{1,2}월|지난달|이번달|전년동월|작년같은달|전년대비|대비|증감률', '', rest)
    for key in choices:
        for word in sorted(terms(c.metrics[key]), key=len, reverse=True):
            residual = residual.replace(word.replace(' ', ''), '')
    residual = re.sub(r'보여줘|알려줘|얼마야|얼마|전체|[이가을를은는로의?.,]', '', residual)

    props = {'metric': {'enum': candidates + ['unknown']},
             'group': {'enum': [group]}, 'month': {'enum': [month]},
             'filters': {'type': 'object', 'properties': {k: {'enum': [v]} for k, v in filters.items()},
                         'required': list(filters), 'additionalProperties': False},
             'yoy': {'enum': [yoy]}}
    schema = {'type': 'object', 'properties': props, 'required': list(props),
              'additionalProperties': False}
    labels = {k: terms(c.metrics[k]) for k in candidates}
    prompt = f"""Choose the matching metric or unknown for an unsupported request.
Metric dictionary: {json.dumps(labels, ensure_ascii=False)}
Question: {question}
Return only a JSON plan conforming to schema."""
    # First inference has a choice across the catalog. Retry once with grounded
    # options when a slot conflicts with the evidence in the user's words.
    options = dict(props, metric={'enum': list(allowed) + ['unknown']},
                   group={'enum': ['total', *c.values]}, yoy={'type': 'boolean'})
    options['filters'] = {'type': 'object', 'additionalProperties': False,
                          'properties': {k: {'enum': list(v)} for k, v in c.values.items()}}
    context = dict(metrics={k: [*terms(v), v['definition']] for k, v in c.metrics.items()},
                   groups={k: terms(c.dims[k]) for k in c.values},
                   filters=c.values, month=month)
    if grounding is not None:
        context = dict(grounding, month=month)
    initial = f"""Map the Korean question to a JSON plan. Use total unless grouped.
yoy means year over year. Only filter explicitly mentioned values. Use unknown if unclear.
{json.dumps(context, ensure_ascii=False)}
Question: {question}"""
    for message, shape in [(initial, dict(schema, properties=options)), (prompt, schema)]:
        plan = call(message, shape)
        if trace is not None:
            trace.append(plan)
        if isinstance(plan, dict) and plan.get('metric') in candidates:
            expected = dict(metric=plan['metric'], month=month, group=group, filters=filters, yoy=yoy)
            if plan == expected:
                break
    else:
        raise ValueError('질문과 조회 조건 불일치')
    if residual or not choices:
        raise ValueError(f"확인이 필요한 표현 '{residual}'. 조회 후보 {plan}")
    return plan
