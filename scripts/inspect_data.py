#!/usr/bin/env python3
"""임의의 가계부 파일(CSV/Excel) 스키마를 한 번에 프로파일링한다.

목적: 사용자가 올린 실제 파일이 analyzer의 스키마 계약(COLUMN_ALIASES /
CATEGORY_TYPE / GUIDE_BUCKET / GROWTH_TYPE)에 어떻게 매핑되는지 즉시 보여줘서,
"파일을 인식 못 한다" 류의 막힘을 코드 수정 전에 진단하기 위함이다.

사용법:
    ./.venv/bin/python scripts/inspect_data.py <파일경로> [--base-month YYYY-MM] [--base-year 2026]

CSV  → 인코딩 추정 · 원본 컬럼 · dtype · 샘플행 · 컬럼 별칭 매핑 ·
       distinct 카테고리와 각 매핑 테이블 적중 여부 · validate_and_clean 결과.
Excel→ 시트 목록 · 월 시트 인식 · read_excel 합산 결과 · 위와 동일한 카테고리 진단.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import pandas as pd

# 프로젝트 루트를 import 경로에 추가 (scripts/ 하위에서 실행되어도 동작)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analyzer as az  # noqa: E402

CSV_ENCODINGS = ["utf-8-sig", "utf-8", "cp949", "euc-kr"]


def _hr(title: str) -> None:
    print(f"\n{'─' * 70}\n{title}\n{'─' * 70}")


def _read_csv_any(path: Path) -> tuple[pd.DataFrame, str]:
    """인코딩을 순차 시도해 CSV를 읽고 (df, 사용한 인코딩) 을 반환한다."""
    last_err = None
    for enc in CSV_ENCODINGS:
        try:
            return pd.read_csv(path, encoding=enc), enc
        except (UnicodeDecodeError, UnicodeError) as e:
            last_err = e
        except Exception as e:  # 파싱 오류 등은 인코딩과 무관 → 즉시 보고
            raise
    raise last_err or RuntimeError("CSV를 읽지 못했습니다.")


def _diagnose_categories(categories: list[str]) -> None:
    """distinct 카테고리들이 각 매핑 테이블에 잡히는지 진단한다."""
    _hr("카테고리 매핑 진단 (analyzer 상수 기준)")
    uniq = sorted(set(str(c).strip() for c in categories if str(c).strip()))
    print(f"distinct 카테고리 {len(uniq)}개\n")
    miss_type, miss_guide, miss_growth = [], [], []
    print(f"{'카테고리':<16} {'CATEGORY_TYPE':<14} {'GUIDE_BUCKET':<22} GROWTH")
    for c in uniq:
        t = az.CATEGORY_TYPE.get(c)
        g = az.GUIDE_BUCKET.get(c, az.OTHER_BUCKET)
        gr = az.GROWTH_TYPE.get(c)
        if t is None:
            miss_type.append(c)
        if c not in az.GUIDE_BUCKET:
            miss_guide.append(c)
        if gr is None:
            miss_growth.append(c)
        t_s = t or "→discretionary(기본)"
        gr_s = gr or "→neutral(기본)"
        print(f"{c:<16} {t_s:<14} {g:<22} {gr_s}")

    if miss_type:
        print(f"\n⚠ CATEGORY_TYPE 미정의 (기본 discretionary 처리됨): {', '.join(miss_type)}")
    if miss_guide:
        print(f"⚠ GUIDE_BUCKET 미매핑 ('{az.OTHER_BUCKET}'로 묶임): {', '.join(miss_guide)}")
    if miss_growth:
        print(f"⚠ GROWTH_TYPE 미정의 (기본 neutral 처리됨): {', '.join(miss_growth)}")
    if not (miss_type or miss_guide or miss_growth):
        print("\n✓ 모든 카테고리가 매핑 테이블에 정의되어 있습니다.")


def _profile_raw(df: pd.DataFrame) -> None:
    _hr("원본 컬럼 & 타입")
    for col in df.columns:
        mapped = az.COLUMN_ALIASES.get(str(col).strip(), str(col).strip().lower())
        flag = "✓필수" if mapped in az.REQUIRED_COLUMNS else ""
        print(f"  {str(col):<18} dtype={str(df[col].dtype):<10} → '{mapped}' {flag}")

    _hr("샘플 (앞 5행)")
    with pd.option_context("display.max_columns", None, "display.width", 120):
        print(df.head().to_string())

    # 표준 컬럼 충족 여부
    norm = az.normalize_columns(df)
    missing = [c for c in az.REQUIRED_COLUMNS if c not in norm.columns]
    _hr("필수 컬럼 충족")
    if missing:
        print(f"✗ 누락: {', '.join(missing)}  (필요: {', '.join(az.REQUIRED_COLUMNS)})")
    else:
        print(f"✓ 필수 컬럼({', '.join(az.REQUIRED_COLUMNS)}) 모두 매핑됨")


def inspect_csv(path: Path, base_month: str | None) -> int:
    df, enc = _read_csv_any(path)
    _hr("파일")
    print(f"  경로: {path}")
    print(f"  인코딩: {enc}   행수: {len(df)}   컬럼수: {len(df.columns)}")

    _profile_raw(df)

    norm = az.normalize_columns(df)
    if "category" in norm.columns:
        _diagnose_categories(norm["category"].tolist())

    _hr("validate_and_clean 결과")
    try:
        clean = az.validate_and_clean(df, base_month=base_month)
        dropped = len(df) - len(clean)
        print(f"✓ 성공: {len(clean)}행 유효 (원본 {len(df)}행, 제외 {dropped}행 — 음수/결측)")
        print(f"  기간: {clean['date'].min().date()} ~ {clean['date'].max().date()}")
        print(f"  월: {sorted(clean['month'].unique())}")
        print(f"  총 지출: {clean['amount'].sum():,.0f}원")
    except ValueError as e:
        print(f"✗ 실패: {e}")
        if base_month is None:
            print("  힌트: 날짜가 '일'(1~31)만 있는 양식이면 --base-month YYYY-MM 을 주세요.")
        return 1
    return 0


def inspect_excel(path: Path, base_year: int) -> int:
    xl = pd.ExcelFile(path)
    _hr("파일 (Excel)")
    print(f"  경로: {path}")
    print(f"  시트 목록: {xl.sheet_names}")
    month_sheets = [s for s in xl.sheet_names if az._MONTH_SHEET_RE.match(str(s))]
    hint = '(없음 — 시트명이 "6월" 형식인지 확인)'
    print(f"  월 시트 인식: {month_sheets or hint}")

    _hr("read_excel 결과")
    try:
        df, income, info = az.read_excel(path, base_year=base_year)
        print(f"✓ 성공: {len(df)}행 합산")
        print(f"  반영된 월: {info.get('months_used')}")
        print(f"  건너뛴 월: {info.get('months_skipped')}")
        print(f"  월평균 소득 추정: {income:,.0f}원" if income else "  월평균 소득: (자산 시트 없음/추정 불가)")
        if "category" in df.columns:
            _diagnose_categories(df["category"].tolist())
    except Exception as e:
        print(f"✗ 실패: {type(e).__name__}: {e}")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="가계부 파일(CSV/Excel) 스키마 프로파일러")
    ap.add_argument("file", type=Path, help="CSV 또는 .xlsx 파일 경로")
    ap.add_argument("--base-month", help="날짜가 '일'만 있는 CSV용 기준 연·월 (예: 2026-06)")
    ap.add_argument("--base-year", type=int, default=2026, help="Excel 월 시트 기준 연도")
    args = ap.parse_args()

    if not args.file.exists():
        print(f"파일이 없습니다: {args.file}", file=sys.stderr)
        return 2

    # pandas FutureWarning 등을 그대로 노출 (조용히 넘어가지 않도록)
    warnings.simplefilter("default")

    suffix = args.file.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        return inspect_excel(args.file, args.base_year)
    return inspect_csv(args.file, args.base_month)


if __name__ == "__main__":
    raise SystemExit(main())
