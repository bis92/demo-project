# 아키텍처

별도의 프론트/백엔드 서버 분리 없이 **한 프로세스에서 실행되는 Streamlit 단일 앱**이다.
핵심은 **계산 ↔ 표현 ↔ 저장**을 파일로 분리한 것이며, 한 계층을 수정할 때 다른 계층과의
계약(정제 DataFrame 스키마)만 지키면 된다.

## 계층 구조

- **`app.py` — 표현(UI) 전용.** Streamlit 위젯·Plotly 차트만 담당. 도메인 계산은 전부
  `analyzer`에 위임하고, 영속화는 `db`에 위임한다. Streamlit 특성상 위젯 조작 시마다
  스크립트가 **위에서 아래로 전체 재실행**되며, 파일 로딩 함수에는 `@st.cache_data`가 걸려 있다.
- **`analyzer.py` — 순수 분석 엔진.** Streamlit 비의존, pandas/numpy만 사용. 데이터 정제부터
  집계·절약가능액/투자·저축 가능액 산출·자연어 인사이트 생성까지 모든 도메인 로직이 여기 있다.
- **`db.py` — SQLite 저장 계층.** `spending.db` 파일 하나. 거래 누적 저장(`transactions`),
  업로드 이력(`uploads`), 설정값(`settings`, 예: 월 실수령 소득)을 관리. 외부 서버·계정·키 불필요.
- **`config.py` — 환경설정 중앙화.** import 시 `.env`를 `load_dotenv`로 주입. 다른 모듈은
  `from config import DB_PATH`처럼 값만 가져다 쓴다. DB 경로는 `DB_PATH` 환경변수로 바꿀 수 있고
  상대경로는 프로젝트 루트 기준으로 해석된다.

## 데이터 흐름

```
업로드(CSV/Excel) → app.load_csv / load_excel
   → analyzer.validate_and_clean / read_excel   (정제)
   → analyzer 집계·산출 함수들                   (분석)
   → app 이 Plotly 차트·지표·인사이트로 렌더
   ↘ (선택) db.save_dataframe 로 영속화 / db.load_transactions 로 누적 재분석
```

## 파일 구조

```
app.py             # Streamlit UI (차트 · 지표 · 인사이트)
analyzer.py        # 분석 엔진 (Streamlit 비의존, 단독 테스트 가능)
db.py              # SQLite 데이터 관리 (거래 누적 저장 · 업로드 이력 · 설정값)
config.py          # .env 로딩 · 설정 중앙 관리 (DB_PATH 등)
generate_sample.py # 6개월치 가상 소비 내역 CSV 생성기
sample_data.csv    # 샘플 데이터 (generate_sample.py 결과)
spending.db        # 로컬 SQLite DB (자동 생성, git 제외)
.env / .env.example# 환경 변수 (실값은 git 제외, 템플릿만 커밋)
.claude/docs/      # 기능·요구사항·아키텍처 문서
```

## 코드를 만질 때 지킬 불변식

- **분류 매핑은 `analyzer.py` 상수에 집중**되어 있다(`COLUMN_ALIASES`, `CATEGORY_TYPE`,
  `growth_type`). 분류를 바꾸려면 코드 곳곳이 아니라 이 상수만 고친다.
  (상세 규칙은 [`data-spec.md`](./data-spec.md) 참고)
- **파생 컬럼(`type`/`month`/`weekday`)은 저장하지 않고 재계산**한다. `db.load_transactions`는
  이를 `analyzer` 규칙으로 다시 만든다 — db 라운드트립을 수정할 때 이 불변식을 깨지 말 것.
- 날짜가 '일(1~31)'만 있는 양식과 `1월/2월…` 월별 시트 엑셀(`read_excel`)을 지원하기 위해
  사이드바의 **기준 연·월(`base_month`)**이 날짜 복원에 쓰인다. 날짜 파싱 로직을 손댈 때 주의.

## 데이터·시크릿

- `spending.db`(개인 소비 데이터)와 `.env`는 `.gitignore`로 커밋에서 제외된다.
- 환경설정 추가 시 `config.py`에 읽기 로직을, `.env.example`에 템플릿 항목을 함께 추가한다.
