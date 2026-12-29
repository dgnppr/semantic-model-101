"""Reproducible local and CI checks for the synthetic transfer model."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

from engine.catalog import Catalog, ROOT, UniqueLoader, database
from engine.compiler import execute
from engine.registry import registry
from engine.interchange import agent_context, ossie


def load(root, name):
    return yaml.load((root / 'governance' / name).read_text(), Loader=UniqueLoader)


def verify(db, catalog, cases):
    results = {}
    covered = set()
    for name, case in cases.items():
        required = {'metric', 'month', 'expected'}
        if not required <= case.keys() <= required | {'group', 'filters', 'growth_pct'}:
            raise ValueError(f'{name}: 검증 항목의 필드 확인 필요')
        metric = catalog.resolve('metrics', case['metric'])
        group = catalog.resolve('dimensions', case['group']) if 'group' in case else 'total'
        plan = dict(metric=metric, group=group, month=case['month'],
                    filters=case.get('filters', {}), yoy='growth_pct' in case)
        result = execute(db, catalog, plan)
        for field, actual in [('expected', 'rows'), ('growth_pct', 'growth_pct')]:
            if field in case and result[actual] != case[field]:
                raise ValueError(f'{name} ({metric}) {field}: 기대 {case[field]}, 실제 {result[actual]}')
        results[name] = result
        covered.add(metric)
    missing = catalog.metrics.keys() - covered
    if missing:
        raise ValueError(f'기대값 누락: {sorted(missing)}')
    return results


def build(root=ROOT):
    with closing(database(root)) as db:
        catalog = Catalog(db, root)
        results = verify(db, catalog, load(root, 'checks.yaml'))
        policy = load(root, 'domain.yaml')
        entries = registry(catalog, policy, load(root, 'decisions.yaml'), results)
        registered = {k: v for k, v in entries.items() if v['status'] != 'review'}
        document, excluded = ossie(catalog, registered, policy['domain'])
        return {
            'registry': registered,
            'agent': agent_context(catalog, registered),
            'ossie': document, 'excluded': excluded,
            'review': {k: v for k, v in entries.items() if v['status'] == 'review'},
            'queries': results,
        }


def registered_catalog(root=ROOT):
    """Compare the local registry with a fresh build before a consumer query."""
    path = root / 'build/registry.json'
    if not path.is_file():
        raise ValueError('등록 목록이 없습니다. python pipeline.py를 먼저 실행하세요.')
    saved = json.loads(path.read_text())
    current = build(root)['registry']
    if saved != current:
        raise ValueError('등록 목록 갱신 필요')
    return current


def require_registered(metric, root=ROOT):
    current = registered_catalog(root)
    if metric not in current:
        raise ValueError(f'{metric}: 미등록 또는 검토 대기')
    return current[metric]


def report(bundle):
    lines = ['# 이체 지표 검증 결과', '',
             f"기대값 대조 {len(bundle['queries'])}건 통과 · 등록 {len(bundle['registry'])}개"
             f" · 검토 대기 {len(bundle['review'])}개", '',
             '| 지표 | 담당 | 결과 | 사유 |', '|---|---|---|---|']
    for section in ('registry', 'review'):
        for key, entry in bundle[section].items():
            reason = ', '.join(entry['reasons'] + entry['blocked_by'])
            label = {'registered': '일반 등록', 'certified': '공용 인증',
                     'review': '검토 대기'}[entry['status']]
            lines.append(f"| {key} | {entry['owner']} | {label} | {reason} |")
    return '\n'.join(lines) + '\n'


def write(path, content):
    with NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as tmp:
        tmp.write(content)
    Path(tmp.name).replace(path)


def run(root):
    output = root / 'build'
    output.mkdir(exist_ok=True)
    # A failed run must not leave a previous successful registry in the output.
    for name in ['registry.json', 'review.json', 'ossie.json', 'excluded.json', 'agent.json', 'queries.json', 'report.md']:
        (output / name).unlink(missing_ok=True)
    bundle = build(root)
    summary = report(bundle)
    for name in ('queries', 'review', 'agent', 'ossie', 'excluded', 'registry'):
        write(output / (name + '.json'), json.dumps(bundle[name], ensure_ascii=False,
              sort_keys=True, indent=2, allow_nan=False) + '\n')
    write(output / 'report.md', summary)
    return summary


if __name__ == '__main__':
    try:
        print(run(ROOT))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error, yaml.YAMLError) as exc:
        sys.exit(f'등록 중단: {exc}')
