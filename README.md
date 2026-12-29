# semantic-model-101

주문 여섯 건으로 결제 매출과 두 순매출을 비교한다. Python 3.9 이상, 표준 라이브러리만 사용한다. 모든 명령은 이 폴더에서 실행한다.

## 1. 모델 없이 계산하기

```sh
python3 -m unittest -v
python3 lab.py paid
python3 lab.py order_net --group channel
python3 lab.py close_net --month 2026-12
```

기본 월은 2026-11이다. 순서대로 전체 240000원, 검색 50000원과 직접 80000원, 전체 -20000원이 나온다. shop.sql은 실행 때마다 메모리 SQLite에 올리는 합성 데이터다. ontology.json은 코드·관계·날짜·분류를, metrics.json은 지표별 환불 귀속과 담당을 담는다. lab.py의 compile_plan은 신뢰하는 저장소 정의로만 SQL을 조립한다. 정의 파일을 외부 입력으로 받지 않는다.

## 2. 한국어 질문으로 조회하기

[Ollama](https://ollama.com/)를 설치하고 앱을 실행하거나 별도 터미널에서 ollama serve를 실행한다.

```sh
ollama pull qwen2.5:1.5b
python3 lab.py '2026년 11월 매출은?'
python3 lab.py '2026년 11월 채널별 주문일 기준 순매출은?'
python3 evaluate.py
```

첫 질문은 되묻고 두 번째는 채널별 합계를 출력한다. 새 질문에 기간과 기준을 모두 적는다. 지원 문형은 연월 + 선택적인 전체/채널별 + 결제 매출/주문일 기준 순매출/환불일 기준 순매출 + 은? 이다. 월은 2026년 11월과 12월만 허용한다. 모델에는 질문과 지표 사전을 보낸다. 로컬 API 주소는 127.0.0.1:11434다.

## 3. 실패 재현하기

before.jsonl과 after.jsonl은 각각 한 번씩 실행한 기록이다. plan은 실행 후보이며 개선 후 group은 Python이 추가했다. ok는 최종 숫자 또는 중단 여부만 비교한다. reason도 직접 확인한다. 모델이나 환경에 따라 출력은 달라질 수 있다.

```sh
demo=$(mktemp -d)
cp *.py *.json shop.sql baseline.patch "$demo/"
(cd "$demo" && patch -p0 < baseline.patch && python3 evaluate.py)
```

baseline.patch는 개선 전 질문 처리 코드를 복원한다. 이 실습은 권한 관리나 자유로운 자연어 해석을 제공하지 않는다.
