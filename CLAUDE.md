# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 개요

CSV/Excel 가계부 한 장을 올리면 소비 패턴을 분석하고, **절약을 통해 투자·저축 가능액을
최적화·최대화**(절약가능액 추정, 소모성 절감 시뮬레이션, 소비 건전성 점수)하도록 코칭하는
**Streamlit 단일 웹앱**(MVP)이다. 별도의 프론트/백엔드 서버 분리 없이 한 프로세스에서 실행된다.
수익률·기간을 가정한 미래자산(복리) 시뮬레이션은 **스코프 밖**이다(스코프는
[`.claude/docs/features.md`](.claude/docs/features.md) 참고).

## 명령어

```bash
# 의존성 설치 (.venv 사용)
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt

# 샘플 데이터(6개월치) 생성 — sample_data.csv 산출
./.venv/bin/python generate_sample.py

# 앱 실행
./.venv/bin/streamlit run app.py
```

테스트 프레임워크는 없다. `analyzer.py`와 `db.py`는 Streamlit에 의존하지 않으므로
표준 라이브러리만으로 단독 검증한다(임시 DB를 쓰려면 `db.DB_PATH`를 교체):

```bash
./.venv/bin/python -c "import pandas as pd, analyzer as az; \
  df = az.validate_and_clean(pd.read_csv('sample_data.csv'), base_month='2026-06'); \
  print(az.summary_metrics(df))"
```

## 문서

작업 전에 관련 문서를 먼저 본다. 상세 내용은 `.claude/docs/`에 정리되어 있다:

- [`.claude/docs/architecture.md`](.claude/docs/architecture.md) — **3계층 분리(app/analyzer/db/config),
  데이터 흐름, 파일 구조, 코드를 만질 때 지킬 불변식, 데이터·시크릿**. 코드 구조를 바꾸기 전 필독.
- [`.claude/docs/features.md`](.claude/docs/features.md) — 제품 개요, 핵심 기능, 스코프, 데이터 관리
- [`.claude/docs/data-spec.md`](.claude/docs/data-spec.md) — CSV/Excel 입력 형식,
  카테고리 분류(`COLUMN_ALIASES` / `CATEGORY_TYPE` / `growth_type`), 정제 DataFrame 스키마 계약

특히 코드를 만질 때 깨지 말아야 할 두 불변식 — ① **분류 매핑은 `analyzer.py` 상수에 집중**,
② **파생 컬럼(`type`/`month`/`weekday`)은 저장하지 않고 재계산** — 의 배경은
[`architecture.md`](.claude/docs/architecture.md)에 있다.
