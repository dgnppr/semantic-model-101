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
- ontology/model.yaml은 테이블의 행 단위, 기본키, 관계 방향, 코드값과 예시 기간을 정의한다.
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
