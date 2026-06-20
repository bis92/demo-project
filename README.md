# 소비 지출 분석 & 자산증식 코치 (MVP)

CSV 한 장을 올리면 **소비 패턴**을 분석하고, **투자/자산증식 관점**에서
"이 소비가 자산에 어떤 의미인지"를 보여주는 Streamlit 웹앱입니다.

## 문서

아키텍처·기능·요구사항 등 상세 문서는 `.claude/docs/`로 분리되어 있습니다.

- [아키텍처](.claude/docs/architecture.md) — 3계층 분리, 데이터 흐름, 파일 구조, 불변식
- [기능 명세](.claude/docs/features.md) — 제품 개요, 핵심 기능, 스코프, 데이터 관리, 면책
- [데이터 입력 요구사항 & 도메인 규칙](.claude/docs/data-spec.md) — CSV/Excel 형식,
  카테고리 분류, 정제 DataFrame 스키마
- 개발 가이드 요약은 [`CLAUDE.md`](CLAUDE.md) 참고

## 빠른 시작

```bash
# 1) 의존성 설치 (이미 .venv가 있다면 생략 가능)
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt

# 2) 샘플 데이터 생성 (선택)
./.venv/bin/python generate_sample.py

# 3) 실행
./.venv/bin/streamlit run app.py
```

브라우저가 자동으로 열리며, 사이드바에서 CSV를 업로드하거나
"샘플 데이터로 둘러보기"를 체크하면 됩니다.

> 입력 CSV/Excel 형식과 카테고리 분류 규칙은
> [데이터 입력 요구사항 & 도메인 규칙](.claude/docs/data-spec.md)을 참고하세요.

## 파일 구조 · 아키텍처

3계층 분리(`app.py` UI / `analyzer.py` 분석 / `db.py` 저장 / `config.py` 설정)와 데이터 흐름,
전체 파일 구조는 [아키텍처 문서](.claude/docs/architecture.md)에 정리되어 있습니다.
데이터 관리(SQLite) 기능과 면책 안내는 [기능 명세](.claude/docs/features.md)를 참고하세요.
