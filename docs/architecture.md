# 같은 이체 지표를 네 가지 환경에서 조회한다면

이 문서는 은행 이체 학습 예제의 설계 비교다. 아래 제품에는 접속하지 않았다. 실제로 실행한 엔진은 SQLite다.

## 지표를 어디에 정의하고 누가 SQL을 만드는가

‘관리점별 이체 완료 건수’를 예로 든다. 이 예제에서 거래 한 건은 이체 요청 한 행이다. 완료 상태만 포함하고 요청일 대신 완료일로 월을 고른다. 계좌를 거쳐 출금 계좌의 관리점을 찾는다.

| 환경 | 모델 작성자가 정할 것 | 소비자가 보내는 요청과 실행 위치 |
|---|---|---|
| [Looker](https://docs.cloud.google.com/looker/docs/how-looker-generates-sql) | LookML의 View에 관리점 차원과 완료 건수 측정값을 정의한다. Explore에서 이체와 계좌의 조인 관계를 설정한다. | Explore의 필드와 필터를 선택하면 Looker가 연결된 DB에 맞는 SQL을 만든다. 에이전트에도 조회 가능한 Explore와 필드만 공개한다. |
| [dbt Semantic Layer](https://docs.getdbt.com/guides/sl-qs) | dbt 모델 위에 엔티티, 시간 차원, 지표를 정의한다. 계좌 키를 통한 모델 연결과 기본 집계 시간을 확인한다. | 클라이언트는 지표 ID와 그룹, 기간을 요청한다. MetricFlow가 모델 관계에 맞춰 SQL을 구성하고 데이터 플랫폼에서 계산한다. |
| [Snowflake](https://docs.snowflake.com/en/user-guide/views-semantic/querying) | Semantic View에 논리 테이블, 관계, 차원, 지표를 등록한다. | Snowflake SQL에서 SEMANTIC_VIEW로 지표와 차원을 조회할 수 있다. [Cortex Analyst](https://docs.snowflake.com/en/user-guide/snowflake-cortex/cortex-analyst)는 Semantic View와 검증한 질문·쿼리 예시를 활용한다. |
| [Databricks](https://docs.databricks.com/aws/en/uc-semantics/metric-views/) | Unity Catalog의 Metric View에 원본, 조인, 차원과 측정값을 YAML로 정의한다. | [SQL에서 MEASURE()](https://docs.databricks.com/aws/en/uc-semantics/metric-views/query)로 측정값을 요청한다. 대시보드나 Genie에서도 같은 뷰를 참조할 수 있다. |

Looker의 Explore, dbt의 지표 요청, 두 데이터 플랫폼의 SQL 객체는 호출 방식이 다르다. 이 예제에서는 공통 요청을 먼저 정의했다. 나중에 다른 실행 환경으로 옮긴다면 각 지표 ID가 해당 환경의 어느 필드나 객체에 연결되는지 매핑하고 동일한 기대값으로 검증한다. 위 제품으로 변환하는 어댑터는 구현하지 않았다.

## 에이전트가 사용할 근거

“2026년 11월 이체 완료 건수”를 일반 Text-to-SQL로 처리할 때 테이블 구조만 제공하면 요청일과 완료일 중 무엇을 사용할지 모델이 정해야 한다. 같은 합성 데이터에서 아래 두 SQL은 문법상 유효하다.

```sql
SELECT COUNT(*) FROM transfers
WHERE requested_on >= '2026-11-01' AND requested_on < '2026-12-01';
-- 요청 7건

SELECT COUNT(*) FROM transfers
WHERE status = 'C' AND completed_on >= '2026-11-01' AND completed_on < '2026-12-01';
-- 완료 5건
```

등록된 지표를 근거로 삼는 방식에서는 프로그램이 먼저 후보를 제한한다. build/agent.json에는 등록된 지표의 ID, 업무 정의, 별칭, 단위, 날짜 기준과 공개 차원·값이 담긴다. 물리 테이블 이름과 고객 ID는 포함하지 않는다.

```sh
python pipeline.py
python lab.py --registered '2026년 11월 이체 완료 건수는?'
```

두 번째 명령은 로컬 Ollama와 qwen2.5:1.5b가 필요하다. 실행할 때 agent.json을 그대로 신뢰하지 않고 검증한 등록 목록으로 같은 내용을 다시 만든다.

```json
{"metric":"transfer_count","month":"2026-11","group":"total","filters":{},"yoy":false}
```

1. 모델에 등록된 후보와 응답 형식을 전달한다. 모델이 물리 SQL을 반환할 필드는 없다.
2. 질문에 없는 필터나 분류가 들어가면 후보를 줄여 한 번 더 요청한다. 등록되지 않은 지표, 모호한 용어, 해결하지 못한 조건은 중단한다.
3. 컴파일러가 지표 정의의 시간, 상태, 조인 경로로 SQL을 만든다. 결과와 함께 사용한 계획, SQL, 파라미터를 남긴다. 조회 실패 시 임의의 원본 테이블 SQL로 전환하지 않는다.

로컬 Qwen 2.5 1.5B로 위 질문을 실행했을 때 첫 응답은 지표 ID를 맞혔지만 지점별 분류와 모바일 필터를 임의로 추가했다. 질문에서 두 조건을 확인할 수 없어 첫 응답은 실행하지 않았다. 두 번째 요청에서 분류를 전체로, 필터를 빈 객체로 제한한 뒤 5건을 확인했다. 등록된 지표만 제공해도 질문에 없는 조건을 선택할 수 있으므로 계획 검증을 별도로 둔다.

실제 에이전트에는 사용자 권한에 맞는 차원과 값만 제공하고 DB 권한도 별도로 제한해야 한다. 이 프로젝트의 --registered는 등록 버전을 확인하는 실습 옵션이다. 접근 제어 기능은 없다. 기대값 9건은 SQL 집계 검증용이며 자유로운 질문에 대한 모델 정확도를 나타내지 않는다.

## OSI에서 Apache Ossie로

[Open Semantic Interchange 초기 발표](https://www.snowflake.com/en/blog/open-semantic-interchanges-specs-finalized/)는 여러 도구 사이에 시맨틱 메타데이터를 주고받는 형식에 초점을 두었다. [공식 저장소](https://github.com/apache/ossie)는 현재 Apache Ossie라는 이름을 사용한다. 이 예제에서는 [특정 커밋의 스키마](https://github.com/apache/ossie/blob/ea92bb72733e9adf9ec3b1be3b213986422ad3df/core-spec/ossie-schema.json)를 사용한다. 0.3.0.dev0은 개발 버전이다. 새 버전으로 옮길 때에는 스키마와 기대값 검사를 다시 실행해야 한다.

| 프로젝트 정보 | build/ossie.json에서의 처리 |
|---|---|
| 엔티티, 물리 매핑, 관계 | datasets의 source, fields, primary_key와 relationships로 옮긴다. |
| 직접 집계하는 등록 지표 | metrics에 집계식, 이름, 정의, 별칭을 넣는다. 이체 완료 조건은 CASE WHEN으로 표현한다. |
| 지표마다 다른 날짜 기준 | ai_context의 설명에 남긴다. 월 필터는 소비자가 해당 날짜에 적용해야 한다. |
| 별도 집계 후 결합하는 수식, 다른 테이블에서 시작하는 측정값 | 현재 변환기가 처리하지 않는다. build/excluded.json에서 제외 이유를 확인한다. |
| 등록 대기 사유, 승인 기록, 권한, 기대값 | 내부 검토 파일과 검증 결과에 둔다. |

```sh
python pipeline.py
python -m pip install 'jsonschema>=4.18,<5'
python validate_ossie.py
```

스키마 검사는 고정한 공개 파일을 내려받아 체크섬부터 확인한다. test_pipeline.py는 내보낸 두 집계식을 예시 DB에서 따로 실행해 11월 요청 금액 540,000원과 완료 건수 5건을 대조한다. 스키마 통과만으로 각 제품의 SQL 방언, 날짜 처리, 조인 경로, 집계 결과까지 같다고 볼 수는 없다.
