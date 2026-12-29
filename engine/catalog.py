"""Load trusted local definitions and verify the SQLite mapping."""
import re
import sqlite3
from pathlib import Path

import yaml
from .expressions import AGGS, formula, units


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or not key.strip():
                raise ValueError(f'{key_node.start_mark.line + 1}행: 문자열 키가 필요합니다.')
            if key in mapping:
                raise ValueError(f'{key_node.start_mark.line + 1}행: 중복 키 {key}')
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping



ROOT = Path(__file__).resolve().parents[1]


def database(root=ROOT):
    db = sqlite3.connect(':memory:')
    db.executescript((root / 'data/bank.sql').read_text())
    db.execute('PRAGMA query_only=ON')
    return db


def identifier(name):
    if not re.fullmatch('[A-Za-z_][A-Za-z_0-9]*', name):
        raise ValueError(f'잘못된 식별자 {name}')
    return '"' + name + '"'


class Catalog:
    def __init__(self, db, root=ROOT):
        try:
            self._load(db, root)
        except (KeyError, TypeError, AttributeError, FileNotFoundError) as exc:
            raise ValueError(f'모델 파일의 필드 또는 구조 확인 필요: {exc}') from exc

    def _load(self, db, root):
        def load(folder):
            path = root / folder / 'model.yaml'
            try:
                return yaml.load(path.read_text(), Loader=UniqueLoader)
            except (yaml.YAMLError, ValueError) as exc:
                raise ValueError(f'{path}: {exc}') from exc
        o, s = load('ontology'), load('semantic')
        self.months = o.get('months', [])
        self.entities, self.edges = o['entities'], o['relationships']
        self.dims, self.segments = s['dimensions'], s['segments']
        self.measures, self.metrics = s['measures'], s['metrics']
        glossary = load('glossary')
        self.ambiguities = glossary.get('ambiguities', {})
        self.names = {}
        for section, specs in [('metrics', self.metrics), ('dimensions', self.dims)]:
            names = self.names[section] = {}
            for key, term in glossary[section].items():
                if key not in specs or not term.get('definition'):
                    raise ValueError(f'용어 정의 또는 연결 확인 필요: {key}')
                for name in [term['label'], *term.get('aliases', [])]:
                    token = name.replace(' ', '')
                    if names.setdefault(token, key) != key or token in {x.replace(' ', '') for x in self.ambiguities}:
                        raise ValueError(f'용어 중복: {name}')
                specs[key].update({k: term[k] for k in ('label', 'definition', 'aliases') if k in term})
            for key, spec in specs.items():
                if key not in glossary[section]:
                    raise ValueError(f'용어 누락: {key}')
        for term, keys in self.ambiguities.items():
            if len(set(keys)) < 2 or not set(keys) <= self.metrics.keys():
                raise ValueError(f'모호한 용어의 후보 확인 필요: {term}')
        physical = o['physical']
        if physical.keys() != self.entities.keys():
            raise ValueError('엔티티와 물리 매핑이 일치하지 않습니다.')
        self.fields = set()
        for name, ent in self.entities.items():
            identifier(name)
            mapping = physical[name]
            columns = mapping['columns']
            ent.update(table=mapping['table'], key=columns[mapping['key']], columns=columns)
            table = identifier(ent['table'])
            info = db.execute(f'pragma table_info({table})').fetchall()
            if [r[1] for r in info if r[5]] != [ent['key']]:
                raise ValueError(f'{table} 단일 기본키 확인 필요')
            if not set(columns.values()) <= {r[1] for r in info}:
                raise ValueError(f'{name}: 물리 컬럼 불일치')
            self.fields.update(name + '.' + logical for logical in columns)
        for edge in self.edges:
            src, dst = (self.entities[edge[k]] for k in ('source', 'target'))
            edge['column'] = src['columns'][edge['column']]
            table = identifier(src['table'])
            keys = db.execute(f'pragma foreign_key_list({table})')
            if edge['type'] != 'many_to_one' or not any(
                    r[2:5] == (dst['table'], edge['column'], dst['key']) for r in keys):
                raise ValueError(f'외래키와 관계 불일치 {edge}')
        self.values = {}
        for name, dim in self.dims.items():
            if not dim.get('private') and ('codes' in dim or 'values' in dim):
                self.values[name] = (o['codesets'][dim['codes']] if 'codes' in dim
                                     else {v: v for v in dim['values']})
            if 'codes' in dim:
                dim['mapping'] = o['codesets'][dim['codes']]
        for name, spec in [*self.dims.items(), *self.measures.items()]:
            if spec['field'] not in self.fields:
                raise ValueError(f'{name} 필드 오류')
        if self.metrics.keys() & self.measures.keys():
            raise ValueError('지표와 측정값 ID 중복')
        for segment in self.segments.values():
            for key, value in segment.items():
                self.encode(key, value)

        self.validate_measures(db)
        for key in self.metrics:
            identifier(key)
            formula(self, key)

    def validate_measures(self, db):
        for name, spec in self.measures.items():
            identifier(name)
            units(spec.get('unit'))
            if spec.get('agg') not in AGGS:
                raise ValueError(f'{name}: 지원하지 않는 집계 함수 {spec.get("agg")}')
            time = spec.get('time')
            if self.dims.get(time, {}).get('type') != 'date':
                raise ValueError(f'{name}: 날짜 차원 확인 필요 ({time})')
            segment = spec.get('segment')
            if segment not in self.segments:
                raise ValueError(f'{name}: 등록되지 않은 조건 {segment}')
            base = spec['field'].split('.')[0]
            source = spec.get('source', base)
            self.path(source, base)
            for dim in [time, *self.segments[segment]]:
                self.path(source, self.dims[dim]['field'].split('.')[0])

        for key, dim in self.dims.items():
            entity, column = dim['field'].split('.')
            table = identifier(self.entities[entity]['table'])
            col = identifier(self.entities[entity]['columns'][column])
            if dim.get('type') == 'date':
                invalid = db.execute(f"SELECT 1 FROM {table} WHERE {col} IS NOT NULL "
                                     f"AND date({col}, '+0 days') IS NOT {col} LIMIT 1")
                if invalid.fetchone():
                    raise ValueError(f'{key}: YYYY-MM-DD 날짜 형식 오류')
            mapping = dim.get('mapping', self.values.get(key))
            if mapping is not None:
                codes = set(mapping.values())
                if len(codes) != len(mapping):
                    raise ValueError(f'{key}: 코드값 중복')
                observed = db.execute(f'SELECT DISTINCT {col} FROM {table}')
                if any(row[0] not in codes for row in observed):
                    raise ValueError(f'{key}: 예시 데이터에 미등록 코드가 있습니다.')

    def resolve(self, section, term):
        specs = {'metrics': self.metrics, 'dimensions': self.dims}[section]
        if term in specs:
            return term
        token = term.replace(' ', '')
        if section == 'metrics':
            for name, candidates in self.ambiguities.items():
                if token == name.replace(' ', ''):
                    labels = [specs[k]['label'] for k in candidates]
                    raise ValueError('지표를 선택하세요. ' + ' / '.join(labels))
        if token not in self.names[section]:
            raise ValueError(f'등록되지 않은 용어: {term}')
        return self.names[section][token]

    def encode(self, key, value):
        mapping = self.dims[key].get('mapping', self.values.get(key, {}))
        if value not in mapping:
            raise ValueError(f'{key} 값 확인 필요')
        return mapping[value]

    def path(self, source, target):
        # Never traverse from one parent to multiple children.
        def walk(node, seen):
            if node == target:
                yield []
                return
            for edge in self.edges:
                if edge['source'] == node and edge['target'] not in seen:
                    for tail in walk(edge['target'], seen | {edge['target']}):
                        yield [edge] + tail
        paths = list(walk(source, {source}))
        if len(paths) != 1:
            raise ValueError(f'{source} → {target} 단일 집계 경로 없음')
        return paths[0]
