"""Route verified definitions to the domain registry or a review queue."""
import ast
import hashlib
import json
from .expressions import formula


def normalize(term):
    return ''.join(term.split()).casefold()


def dependencies(catalog, metric):
    tree = ast.parse(catalog.metrics[metric]['expression'], mode='eval')
    return sorted({n.id for n in ast.walk(tree)
                   if isinstance(n, ast.Name) and n.id in catalog.metrics})


def revision(data):
    content = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(content.encode()).hexdigest()


def registry(catalog, policy, decisions, results):
    if set(policy) != {'domain', 'owner', 'metrics', 'external_terms'}:
        raise ValueError('도메인 정책 필드 확인 필요')
    scopes = policy['metrics']
    if not policy['owner'] or not policy['domain'] or set(scopes) != set(catalog.metrics):
        raise ValueError('모든 지표의 담당 도메인과 등록 범위가 필요합니다.')
    if not isinstance(decisions, dict) or decisions.keys() - scopes.keys():
        raise ValueError('검토 기록에 미등록 지표가 있습니다.')
    external = {}
    for domain, terms in policy['external_terms'].items():
        for name, definition in terms.items():
            external.setdefault(normalize(name), []).append(
                dict(domain=domain, term=name, definition=definition))

    entries = {}
    # Cycles and unresolved names have already been checked by Catalog.
    def visit(key):
        if key in entries:
            return entries[key]
        spec = catalog.metrics[key]
        scope = scopes[key]
        if scope not in ('shared', 'internal'):
            raise ValueError(f'{key}: 등록 범위 오류')
        conflicts = [item for term in [spec['label'], *spec.get('aliases', [])]
                     for item in external.get(normalize(term), [])]
        deps = dependencies(catalog, key)
        blocked = [dep for dep in deps if visit(dep)['status'] == 'review']
        reasons = []
        if scope == 'shared':
            reasons.append('공용 지표 신청')
        if conflicts:
            reasons.append('다른 도메인과 용어 중복')
        if blocked:
            reasons.append('선행 지표 검토 대기')
        _, measures = formula(catalog, key)
        # Include dependency revisions even when a changed definition happens
        # to yield the same example totals.
        version = revision(dict(
            metric=spec, scope=scope, owner=policy['owner'], domain=policy['domain'],
            conflicts=conflicts, measures={m: catalog.measures[m] for m in measures},
            dimensions=catalog.dims, entities=catalog.entities, edges=catalog.edges,
            segments={catalog.measures[m]['segment']: catalog.segments[catalog.measures[m]['segment']]
                      for m in measures},
            dependencies={d: entries[d]['revision'] for d in deps},
            examples={n: r for n, r in results.items() if r['plan']['metric'] == key}))
        decision = decisions.get(key)
        status = 'review' if reasons else 'registered'
        if key in decisions:
            fields = {'reviewer', 'revision', 'reason'}
            if (not isinstance(decision, dict) or set(decision) != fields
                    or not all(isinstance(v, str) and v.strip() for v in decision.values())
                    or decision['reviewer'] == policy['owner']):
                raise ValueError(f'{key}: 검토자, 버전, 검토 근거 확인 필요')
            if decision['revision'] != version:
                reasons.append('검토 이후 정의 변경')
                status = 'review'
            elif not blocked:
                status = 'certified' if scope == 'shared' else 'registered'
        entries[key] = dict(**spec, scope=scope, domain=policy['domain'], owner=policy['owner'],
                            status=status, reasons=reasons, revision=version, decision=decision,
                            conflicts=conflicts, blocked_by=blocked, dependencies=deps,
                            measures=measures)
        return entries[key]

    for key in sorted(scopes):
        visit(key)
    return entries
