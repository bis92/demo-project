"""analyzer.py 핵심 엔진 단위 테스트.

설계 원칙: 계산 함수의 기대값은 '함수가 지금 뱉는 값'이 아니라 **손으로 직접
계산한 값**을 단언한다. 따라서 실패하는 테스트는 테스트 버그가 아니라 계산식
버그 후보다 (코드에 맞춰 완화하지 말 것).
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

import analyzer as az


# ─────────────────────────────────────────────────────────────────────────────
# normalize_columns
# ─────────────────────────────────────────────────────────────────────────────
def test_normalize_columns_korean_headers():
    df = pd.DataFrame({"날짜": [], "금액": [], "카테고리": [], "가맹점": []})
    out = az.normalize_columns(df)
    assert list(out.columns) == ["date", "amount", "category", "merchant"]


def test_normalize_columns_lowercases_unknown():
    df = pd.DataFrame({"DATE": [], "Foo": []})
    out = az.normalize_columns(df)
    assert list(out.columns) == ["date", "foo"]


# ─────────────────────────────────────────────────────────────────────────────
# validate_and_clean — 검증/정제 (엣지 케이스 최우선)
# ─────────────────────────────────────────────────────────────────────────────
def test_validate_missing_required_column_raises():
    df = pd.DataFrame({"date": ["2026-06-01"], "amount": [1000]})  # category 누락
    with pytest.raises(ValueError, match="필수 컬럼"):
        az.validate_and_clean(df)


def test_validate_all_invalid_raises():
    df = pd.DataFrame({"date": ["bad", "bad"], "amount": ["x", "y"], "category": ["a", "b"]})
    with pytest.raises(ValueError, match="유효한 지출 데이터가 없습니다"):
        az.validate_and_clean(df)


def test_validate_strips_currency_symbols():
    df = pd.DataFrame({
        "date": ["2026-06-01"],
        "amount": ["₩1,200원"],
        "category": ["식비"],
    })
    out = az.validate_and_clean(df)
    assert out["amount"].iloc[0] == 1200.0


def test_validate_excludes_non_positive_amounts():
    df = pd.DataFrame({
        "date": ["2026-06-01", "2026-06-02", "2026-06-03"],
        "amount": [1000, -500, 0],     # 음수(환불)·0 제외, 양수만 남음
        "category": ["식비", "식비", "식비"],
    })
    out = az.validate_and_clean(df)
    assert len(out) == 1
    assert out["amount"].iloc[0] == 1000.0


def test_validate_drops_null_dates():
    df = pd.DataFrame({
        "date": ["2026-06-01", "not-a-date"],
        "amount": [1000, 2000],
        "category": ["식비", "식비"],
    })
    out = az.validate_and_clean(df)
    assert len(out) == 1


def test_validate_adds_derived_columns():
    df = pd.DataFrame({
        "date": ["2026-06-15"],
        "amount": [1000],
        "category": ["월세"],
    })
    out = az.validate_and_clean(df)
    assert out["type"].iloc[0] == "essential"      # 월세 → essential
    assert out["month"].iloc[0] == "2026-06"
    assert out["weekday"].iloc[0] == 0             # 2026-06-15 은 월요일


def test_validate_unknown_category_falls_back_to_discretionary():
    df = pd.DataFrame({
        "date": ["2026-06-01"],
        "amount": [1000],
        "category": ["듣도보도못한카테고리"],
    })
    out = az.validate_and_clean(df)
    assert out["type"].iloc[0] == "discretionary"


def test_validate_fills_missing_optional_columns():
    df = pd.DataFrame({"date": ["2026-06-01"], "amount": [1000], "category": ["식비"]})
    out = az.validate_and_clean(df)
    for opt in ("merchant", "payment", "memo"):
        assert opt in out.columns
        assert out[opt].iloc[0] == ""


# ─────────────────────────────────────────────────────────────────────────────
# _parse_dates — '일만 있는 가계부 양식' (base_month 명시로 결정적 검증)
# ─────────────────────────────────────────────────────────────────────────────
def test_parse_dates_day_only_with_base_month():
    s = pd.Series(["1", "15", "28"])
    out = az._parse_dates(s, base_month="2026-06")
    assert list(out) == [
        pd.Timestamp("2026-06-01"),
        pd.Timestamp("2026-06-15"),
        pd.Timestamp("2026-06-28"),
    ]


# ─────────────────────────────────────────────────────────────────────────────
# 분류 매핑 상수 / growth_type
# ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("category,expected", [
    ("월세", "essential"),
    ("식비", "semi"),
    ("외식", "discretionary"),
])
def test_category_type_mapping(category, expected):
    assert az.CATEGORY_TYPE[category] == expected


@pytest.mark.parametrize("category,expected", [
    ("투자", "growth"),
    ("여행", "value"),
    ("카페/간식", "wasteful"),
    ("월세", "neutral"),                # 미정의 → neutral fallback
    ("존재하지않는카테고리", "neutral"),
])
def test_growth_type(category, expected):
    assert az.growth_type(category) == expected


def test_savable_ratio_values():
    assert az.SAVABLE_RATIO == {"essential": 0.0, "semi": 0.5, "discretionary": 1.0}


# ─────────────────────────────────────────────────────────────────────────────
# 집계: summary_metrics / by_category / by_type / by_month
# ─────────────────────────────────────────────────────────────────────────────
def test_summary_metrics(one_month_df):
    m = az.summary_metrics(one_month_df)
    assert m["total"] == 200000.0
    assert m["count"] == 3
    assert m["n_months"] == 1
    assert m["monthly_avg"] == 200000.0
    assert m["avg_txn"] == pytest.approx(200000 / 3)


def test_by_category_sorted_and_share(one_month_df):
    g = az.by_category(one_month_df)
    # 금액 내림차순: 월세(10만) > 식비(6만) > 외식(4만)
    assert list(g["category"]) == ["월세", "식비", "외식"]
    assert g["share"].sum() == pytest.approx(1.0)
    assert g.iloc[0]["share"] == pytest.approx(0.5)   # 10만/20만


def test_by_type_order_and_shares(one_month_df):
    g = az.by_type(one_month_df)
    assert list(g["type"]) == ["essential", "semi", "discretionary"]
    shares = dict(zip(g["type"], g["share"]))
    assert shares["essential"] == pytest.approx(0.5)   # 10만/20만
    assert shares["semi"] == pytest.approx(0.3)        # 6만/20만
    assert shares["discretionary"] == pytest.approx(0.2)  # 4만/20만


def test_by_month_groups(three_month_df):
    g = az.by_month(three_month_df)
    assert list(g["month"]) == ["2026-04", "2026-05", "2026-06"]
    assert list(g["amount"]) == [30000, 30000, 50000]


# ─────────────────────────────────────────────────────────────────────────────
# 투자/저축 가능액 계산 (핵심 — 손계산 기대값)
# ─────────────────────────────────────────────────────────────────────────────
def test_savable_monthly(one_month_df):
    # 0*10만(essential) + 0.5*6만(semi) + 1.0*4만(disc) = 7만, n_months=1
    assert az.savable_monthly(one_month_df) == pytest.approx(70000.0)


def test_savings_projection_without_income(one_month_df):
    proj = az.savings_projection(one_month_df, monthly_income=None)
    assert proj["base_mode"] == "savable"
    assert proj["base"] == pytest.approx(70000.0)
    assert proj["yearly"] == pytest.approx(840000.0)


def test_savings_projection_with_income(one_month_df):
    # 소득 200만 - 월지출 20만 = 180만
    proj = az.savings_projection(one_month_df, monthly_income=2_000_000)
    assert proj["base_mode"] == "savings"
    assert proj["base"] == pytest.approx(1_800_000.0)
    assert proj["yearly"] == pytest.approx(21_600_000.0)


def test_savings_projection_income_below_spend_floors_at_zero(one_month_df):
    # 소득(10만) < 월지출(20만) → base = max(음수, 0) = 0
    proj = az.savings_projection(one_month_df, monthly_income=100_000)
    assert proj["base"] == 0.0


def test_improvement_plan(one_month_df):
    # 소모성(wasteful)=외식 4만. cut_rate 0.5 → cut=2만
    # cur_base = savable_monthly = 7만 (income 없음) → new_base = 9만
    plan = az.improvement_plan(one_month_df, monthly_income=None, cut_rate=0.5)
    assert plan["wasteful_monthly"] == pytest.approx(40000.0)
    assert plan["cut_monthly"] == pytest.approx(20000.0)
    assert plan["cut_yearly"] == pytest.approx(240000.0)
    assert plan["cur_base"] == pytest.approx(70000.0)
    assert plan["new_base"] == pytest.approx(90000.0)
    assert plan["new_yearly"] == pytest.approx(1_080_000.0)


# ─────────────────────────────────────────────────────────────────────────────
# 건전성 점수 (손계산: penalty 가중합)
# ─────────────────────────────────────────────────────────────────────────────
def test_spending_health_score(one_month_df):
    # disc_share = 4만/20만 = 0.2 → disc_pen = 0.2/0.5 = 0.4
    # habit_share(외식 포함) = 4만/20만 = 0.2 → habit_pen = 0.2/0.3 = 0.6667
    # cv = 0 (단일 월) → cv_pen = 0
    # penalty = 0.5*0.4 + 0.3*0.6667 + 0.2*0 = 0.4 → score = round(60) = 60 → B
    h = az.spending_health_score(one_month_df)
    assert h["score"] == 60
    assert h["grade"] == "B"
    assert h["disc_share"] == pytest.approx(0.2)
    assert h["habit_share"] == pytest.approx(0.2)
    assert h["cv"] == 0.0


def test_health_score_in_valid_range(three_month_df):
    h = az.spending_health_score(three_month_df)
    assert 0 <= h["score"] <= 100
    assert h["grade"] in {"A", "B", "C", "D"}


# ─────────────────────────────────────────────────────────────────────────────
# 기간 슬라이싱: window_slice / trend_summary
# ─────────────────────────────────────────────────────────────────────────────
def test_window_slice_none_returns_all_and_empty_previous(three_month_df):
    current, previous = az.window_slice(three_month_df, months=None)
    assert len(current) == 3
    assert previous.empty


def test_window_slice_one_month(three_month_df):
    # end=2026-06-10, 최근 1개월(>05-10,<=06-10)=06-10 / 직전(>04-10,<=05-10)=05-10
    current, previous = az.window_slice(three_month_df, months=1)
    assert list(current["amount"]) == [50000]
    assert list(previous["amount"]) == [30000]


def test_trend_summary_change_computed(three_month_df):
    s = az.trend_summary(three_month_df, months=1)
    assert s["total"] == pytest.approx(50000.0)
    assert s["prev_total"] == pytest.approx(30000.0)
    assert s["change"] == pytest.approx((50000 - 30000) / 30000)


def test_trend_summary_change_none_when_no_previous(three_month_df):
    s = az.trend_summary(three_month_df, months=None)
    assert s["change"] is None


# ─────────────────────────────────────────────────────────────────────────────
# 가이드 비교: budget_comparison (소득 대비)
# ─────────────────────────────────────────────────────────────────────────────
def test_budget_comparison_basics(one_month_df):
    cmp = az.budget_comparison(one_month_df, monthly_income=1_000_000)
    # 식비 버킷(식비 6만 + 외식 4만 = 10만), 주거비(월세 10만)
    rows = {r["bucket"]: r for r in cmp["rows"]}
    assert rows["식비"]["actual_amt"] == pytest.approx(100000.0)
    assert rows["식비"]["target_amt"] == pytest.approx(200000.0)   # 100만 * 0.20
    assert rows["주거비"]["target_amt"] == pytest.approx(100000.0)  # 100만 * 0.10
    # 총지출 20만, 저축 = 100만 - 20만 = 80만
    assert cmp["total_spend_monthly"] == pytest.approx(200000.0)
    assert cmp["savings"] == pytest.approx(800000.0)
    assert cmp["spend_ratio"] == pytest.approx(0.2)


# ─────────────────────────────────────────────────────────────────────────────
# 인사이트 생성 (스모크: 타입·비어있지 않음)
# ─────────────────────────────────────────────────────────────────────────────
def test_insights_returns_nonempty_strings(one_month_df):
    out = az.insights(one_month_df, monthly_income=2_000_000)
    assert isinstance(out, list)
    assert out and all(isinstance(s, str) and s for s in out)


def test_guide_insights_returns_strings(one_month_df):
    cmp = az.budget_comparison(one_month_df, monthly_income=2_000_000)
    out = az.guide_insights(cmp)
    assert isinstance(out, list)
    assert all(isinstance(s, str) for s in out)


def test_improvement_insights_returns_strings(one_month_df):
    plan = az.improvement_plan(one_month_df, monthly_income=None, cut_rate=0.5)
    out = az.improvement_insights(one_month_df, plan)
    assert isinstance(out, list)
    assert all(isinstance(s, str) for s in out)
