# 시맨틱 레이어 설계와 구현

은행 이체 집계를 소재로 만든 학습용 예시 프로젝트다. 데이터, 코드, 관계, 업무 기준은 모두 임의로 정했다. 실제 금융기관의 데이터나 업무 규정을 사용하지 않는다. 실행할 때마다 data/bank.sql로 메모리에서 SQLite 데이터베이스를 만든다.

## 실행

Python 3.9 이상에서 다음 명령을 실행한다.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python lab.py --check
python -m unittest -v
python lab.py --metric '완료 이체액' --group 지점 --month 2026-11
python lab.py --metric '이체 고객 수' --month 2026-11
python lab.py completed_amount --group branch --filters '{"channel":"모바일"}' --month 2026-11
```

첫 조회는 B001 350,000원, B002 200,000원이다. 전체 고객은 3명이다. 모바일만 조회하면 B001 300,000원, B002 80,000원이다. 이름을 입력할 때 --metric을 사용한다. 모호한 이름인 이체 금액은 후보를 출력하고 종료한다.

## 모델

- glossary/model.yaml은 표준 용어, 정의, 별칭과 모호한 표현을 연결한다.
- ontology/model.yaml은 논리 엔티티와 물리 매핑, 테이블의 행 단위, 기본키, 관계 방향, 코드값과 예시 기간을 정의한다.
- semantic/model.yaml은 차원, 공통 조건, 측정값과 지표 수식을 정의한다. source를 명시하면 그 엔티티에서 출발해 집계할 열을 찾는다. 생략하면 집계 대상 열의 엔티티에서 출발한다.
- engine/catalog.py는 기본키와 외래키를 대조하고 유일한 다대일 경로를 찾는다. engine/compiler.py는 측정값별 집계 SQL을 만들고 지표 수식을 적용한다.

## 모델 검증

`python lab.py --check`는 세 YAML과 합성 데이터를 읽는다. 같은 키의 중복 선언, 잘못된 키 관계, 미등록 코드, 날짜 차원과 집계 함수, 지표 수식의 순환 참조 및 단위를 검사한다. 실패하면 종료 코드 1과 오류 내용을 출력한다. 일반 조회 전에도 같은 검사를 수행한다.

- 날짜 차원에는 `type: date`를 표시하고 값은 YYYY-MM-DD로 저장한다. 아직 완료되지 않은 거래의 완료일은 NULL일 수 있다.
- 측정값과 지표에 단위를 적는다. 덧셈과 뺄셈은 같은 단위만 허용한다. 고객당 금액은 원/명, 건당 금액은 원/건이다. 단위 없는 비율은 문자열 `'1'`로 표시한다.
- 같은 원 단위인 요청 금액과 완료 금액을 바꿔 쓰는 오류는 단위 검사로 구별할 수 없다. test_lab.py에서 기간 경계, 상태와 고객 중복을 포함한 기대값을 별도로 대조한다.

test_lab.py의 test_new_metric은 임시 복사본에 건당 이체 금액을 추가한다. 기존 측정값으로 계산할 수 있어 용어사전과 시맨틱 모델만 수정한다.

거래는 원화이고 계좌마다 고객과 관리점이 하나씩 있으며 기간 중 변경되지 않는다고 가정한다. 한 번에 월 하나와 분류 하나를 선택한다. 실제 원장 대사, 권한 관리, 취소와 정정 거래는 범위에서 제외한다.

## 선택 실습

별도 자연어 인터페이스는 Ollama 앱과 qwen2.5:1.5b 모델이 필요하다. python evaluate.py로 results.jsonl의 질문을 다시 실행할 수 있다. 위의 구조화된 조회와 단위 테스트는 Ollama를 호출하지 않는다.

## 지표 등록 파이프라인

[if(kakao)26 세션](https://if.kakao.com/2026/session/time-table?sessionId=94&tab=day1) [Meaning as Code](https://www.youtube.com/watch?v=iwyK9nnRQQs)의 주제와 발표 정리에서 도메인 단위 작성, 공통 검증, 일반 등록과 공용 검토의 구분을 참고했다. 파일 규격과 분기 조건, SQLite, GitHub Actions는 이 실습용으로 설계했다. 카카오 내부 코드나 공식 모델 규격을 포함하지 않는다.

```sh
python -m unittest discover -v
python pipeline.py
python lab.py --registered transfer_count --month 2026-11
```

1. ontology/model.yaml의 entities는 개념과 행 단위, physical은 실제 테이블과 열을 연결한다. DB에서 customer_id 열을 client_key로 바꾸면 physical.account.columns.customer_id의 값만 바꾼다.
2. governance/checks.yaml에 사람이 계산한 기대값을 적는다. 지표마다 한 건 이상 필요하다. 조회 조건을 지표 ID로 변환하고 SQLite 메타데이터와 조인 경로를 확인한 뒤 SQL을 생성해 실행한다. 기대값이 다르면 등록을 중단한다.
3. governance/domain.yaml에서 담당 팀과 지표별 범위(internal/shared)를 정한다. external_terms는 타 도메인 용어사전의 예시다. 동일 도메인의 중복 용어는 오류로 처리한다. 다른 도메인과 이름·별칭이 겹치거나 공용 등록을 요청하면 검토 목록으로 보낸다. 선행 지표가 대기 중이면 이를 참조한 지표도 대기한다.
4. build/report.md에서 결과를, queries.json에서 조회 계획·SQL·실행값을, registry.json과 review.json에서 등록 목록과 검토 사유를 확인한다. 실패한 실행은 기존 로컬 산출물을 남기지 않는다.
5. 기본 lab.py는 개발용으로 미등록 지표도 조회한다. --registered는 현재 정의로 재검증하고 로컬 등록 목록과 대조한다. 이 옵션은 실습용이며 보안 경계가 아니다.

### 검토 실습

기본 상태에서 이체 완료 금액은 공용 신청, 이체 고객 수는 타 도메인 용어 중복, 고객당 금액은 선행 지표 미승인으로 대기한다. 검토자는 정의와 검증 결과를 확인하고, 충돌을 해소한 후 승인하는 경우에만 governance/decisions.yaml의 빈 객체를 아래 형태의 기록으로 교체한다. 아래 값은 예시이며 실제 승인 기록이 아니다.

```yaml
completed_amount:
  reviewer: example-reviewer
  revision: "검토한 review.json에서 해당 지표의 revision 복사"
  reason: "판단 근거 기록"
```

다시 python pipeline.py를 실행하면 일치하는 버전만 등록한다. 승인된 shared 지표에는 certified가 표시된다. 용어와 수식, 물리 매핑, 검증 결과, 선행 지표 등 검토 대상이 바뀌면 이전 기록으로 등록되지 않는다. 공통 차원과 엔티티는 보수적으로 모든 지표의 버전에 포함한다. 이 예제는 검토자의 실명이나 권한을 검증하지 않는다. 실제 운영 시에는 검토 파일과 정책 변경에 독립된 승인자가 필요하다.

### CI

.github/workflows/semantic.yml은 PR, main 푸시, 수동 실행에서 테스트 후 파이프라인을 실행한다. 성공하면 실행 요약과 커밋별 아티팩트(14일 보관)를 만든다. PR 결과는 검토용이며 외부 카탈로그에 배포하지 않는다. CI는 로컬 언어 모델이나 금융 시스템에 연결하지 않는다.

## 제품 비교와 교환 형식

[Looker·dbt·Snowflake·Databricks 비교, 에이전트 설계와 Apache Ossie 변환](docs/architecture.md)

파이프라인은 등록된 지표에서 에이전트용 agent.json과 교환용 ossie.json을 생성한다. 변환할 수 없는 등록 지표는 excluded.json에 남는다. CI는 validate_ossie.py로 공식 개발 스키마를 확인한 후 결과를 업로드한다. 자연어 조회 시 --registered를 지정하면 모델 호출 전에도 등록된 지표만 후보로 제공한다.
