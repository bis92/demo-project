#!/usr/bin/env python3
"""Streamlit 없이 분석 파이프라인을 통째로 점검하는 헤드리스 스모크 테스트.

목적: app.py를 띄우지 않고도 analyzer의 핵심 경로(로딩→정제→집계→인사이트)가
sample_data.csv에서 끝까지 도는지 빠르게 확인한다. pandas FutureWarning은
에러로 승격해 조용한 회귀를 잡는다. 실패 시 비정상 종료코드를 반환한다.

사용법:
    ./.venv/bin/python scripts/smoke.py
"""
from __future__ import annotations

import sys
import traceback
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import analyzer as az  # noqa: E402

SAMPLE = ROOT / "sample_data.csv"
BASE_MONTH = "2026-06"

# FutureWarning을 에러로 승격 (pandas 동작 변경을 조용히 넘기지 않음)
warnings.simplefilter("error", FutureWarning)

checks: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    checks.append((name, bool(cond), detail))
    mark = "✓" if cond else "✗"
    print(f"  {mark} {name}" + (f" — {detail}" if detail else ""))


def main() -> int:
    if not SAMPLE.exists():
        print(f"sample_data.csv 가 없습니다. 먼저 생성하세요:\n"
              f"  ./.venv/bin/python generate_sample.py", file=sys.stderr)
        return 2

    print("=== 분석 파이프라인 스모크 테스트 ===")

    # 1. 로딩 & 정제
    raw = pd.read_csv(SAMPLE)
    df = az.validate_and_clean(raw, base_month=BASE_MONTH)
    check("validate_and_clean", len(df) > 0, f"{len(df)}행")
    check("파생 컬럼(type/month/weekday) 존재",
          {"type", "month", "weekday"}.issubset(df.columns))
    check("금액은 양수만", (df["amount"] > 0).all())

    # 2. 요약 지표
    m = az.summary_metrics(df)
    check("summary_metrics 반환", isinstance(m, dict) and len(m) > 0)

    # 3. 집계류
    check("by_category", len(az.by_category(df)) > 0)
    check("by_month", len(az.by_month(df)) > 0)
    check("by_type", len(az.by_type(df)) > 0)
    check("top_merchants", az.top_merchants(df) is not None)

    # 4. 추이 (3·6·12개월)
    for months in (3, 6, 12):
        ts = az.trend_summary(df, months)
        check(f"trend_summary({months}개월)", isinstance(ts, dict))

    # 5. 가이드 비교 & 인사이트 (월소득 가정)
    income = 3_000_000.0
    cmp = az.budget_comparison(df, income)
    check("budget_comparison", isinstance(cmp, dict))
    check("guide_insights", isinstance(az.guide_insights(cmp), list))

    # 6. 개선/절약/건전성
    check("growth_breakdown", len(az.growth_breakdown(df)) > 0)
    check("savable_monthly >= 0", az.savable_monthly(df) >= 0)
    score = az.spending_health_score(df)
    check("spending_health_score", isinstance(score, dict))

    failed = [n for n, ok, _ in checks if not ok]
    print(f"\n{'─' * 50}")
    if failed:
        print(f"✗ 실패 {len(failed)}/{len(checks)}: {', '.join(failed)}")
        return 1
    print(f"✓ 전체 통과 ({len(checks)}/{len(checks)})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        print("\n✗ 예외 발생:")
        traceback.print_exc()
        raise SystemExit(1)
