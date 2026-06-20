# 프로젝트 문서

이 디렉터리는 제품의 **도메인 명세**(무엇을 하는가 / 무엇을 입력받는가)와 **아키텍처**(어떻게
구성되는가)를 모은 곳이다. 개발 가이드 요약은 루트의 [`CLAUDE.md`](../../CLAUDE.md), 실행 방법은
[`README.md`](../../README.md)를 참고한다.

- [`architecture.md`](./architecture.md) — 3계층 분리(app/analyzer/db/config), 데이터 흐름,
  파일 구조, 코드를 만질 때 지킬 불변식, 데이터·시크릿
- [`features.md`](./features.md) — 제품 개요, 핵심 기능, 스코프, 데이터 관리 기능, 면책
- [`data-spec.md`](./data-spec.md) — 입력 데이터 요구사항(CSV/Excel), 카테고리 분류 규칙,
  정제된 DataFrame 스키마 계약
