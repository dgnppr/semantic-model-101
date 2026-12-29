"""Ask in Korean, select a metric directly, or run a reviewed JSON plan."""
import argparse
import datetime as dt
import json
from urllib.error import URLError
from engine.catalog import Catalog, database
from engine.compiler import execute
from llm.interpreter import interpret


def main():
    parser = argparse.ArgumentParser()
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--check', action='store_true', help='모델과 예시 데이터 검증')
    inputs.add_argument('--metric', help='지표 이름, 별칭 또는 ID')
    inputs.add_argument('request', nargs='?', help='한국어 질문, 지표 ID 또는 검토한 JSON')
    parser.add_argument('--registered', action='store_true', help='등록된 버전의 지표만 조회')
    parser.add_argument('--month', default='2026-11')
    parser.add_argument('--group', default='total')
    parser.add_argument('--filters', default='{}')
    parser.add_argument('--yoy', action='store_true')
    parser.add_argument('--today', type=dt.date.fromisoformat, default=dt.date.today())
    args = parser.parse_args()
    db = database()
    trace = []
    try:
        c = Catalog(db)
        if args.check:
            print(json.dumps(dict(valid=True, metrics=list(c.metrics)), ensure_ascii=False))
            return 0
        if args.metric is not None or args.request in c.metrics:
            metric = c.resolve('metrics', args.metric if args.metric is not None else args.request)
            group = 'total' if args.group == 'total' else c.resolve('dimensions', args.group)
            p = dict(metric=metric, month=args.month, group=group,
                     filters=json.loads(args.filters), yoy=args.yoy)
        elif args.request.lstrip().startswith('{'):
            p = json.loads(args.request)
        else:
            grounding = None
            if args.registered:
                from engine.interchange import agent_context
                from pipeline import registered_catalog
                grounding = agent_context(c, registered_catalog())
            p = interpret(c, args.request, args.today, trace=trace, grounding=grounding)
        if args.registered:
            from pipeline import require_registered
            require_registered(p['metric'])
        result = execute(db, c, p)
    except (ValueError, URLError, TimeoutError) as exc:
        result = {'stop': str(exc)}
    finally:
        db.close()
    print(json.dumps(dict(attempts=trace, **result), ensure_ascii=False, indent=2))
    return int('stop' in result)


if __name__ == '__main__':
    raise SystemExit(main())
