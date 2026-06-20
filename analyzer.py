"""소비 지출 분석 엔진.

표준 CSV 컬럼을 입력받아 소비 패턴과 '투자/자산증식 관점'의 지표를 계산한다.
이 모듈은 Streamlit에 의존하지 않으므로 단독 테스트가 가능하다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

# ─────────────────────────────────────────────────────────────────────────────
# 표준 CSV 스키마
# ─────────────────────────────────────────────────────────────────────────────
# 필수 컬럼: date(날짜), amount(금액), category(카테고리)
# 선택 컬럼: merchant(가맹점), payment(결제수단), memo(메모)
REQUIRED_COLUMNS = ["date", "amount", "category"]
OPTIONAL_COLUMNS = ["merchant", "payment", "memo"]

# 한글 컬럼명 → 표준 영문 컬럼명 매핑 (사용자가 한글 헤더를 써도 인식)
COLUMN_ALIASES = {
    "날짜": "date",
    "일자": "date",
    "거래일": "date",
    "거래일시": "date",
    "금액": "amount",
    "가격": "amount",
    "결제금액": "amount",
    "사용금액": "amount",
    "지출액": "amount",
    "카테고리": "category",
    "분류": "category",
    "업종": "category",
    "가맹점": "merchant",
    "항목": "merchant",
    "내역": "merchant",
    "적요": "merchant",
    "사용처": "merchant",
    "상호": "merchant",
    "결제수단": "payment",
    "결제방법": "payment",
    "타입": "payment",
    "카드": "payment",
    "메모": "memo",
    "비고": "memo",
}

# ─────────────────────────────────────────────────────────────────────────────
# 카테고리 분류: 자산증식 관점에서 '필수 고정' vs '재량(절약가능)' 으로 나눈다.
# ─────────────────────────────────────────────────────────────────────────────
#   essential   : 생존/생활에 필요해 줄이기 어려운 지출
#   semi        : 일부 절약 가능 (식비 등) — 재량 환산 시 50%만 절약가능으로 본다
#   discretionary: 마음만 먹으면 줄일 수 있는 지출 (투자 재원의 핵심 후보)
CATEGORY_TYPE = {
    # 필수 고정
    "주거/통신": "essential",
    "주거": "essential",
    "월세": "essential",
    "관리비": "essential",
    "통신": "essential",
    "핸드폰": "essential",
    "공과금": "essential",
    "대출이자": "essential",
    "의료": "essential",
    "교육": "essential",
    "보험": "essential",
    "교통": "essential",
    "교통비": "essential",
    # 준필수 (절약가능 50%)
    "생활": "semi",
    "생필품": "semi",
    "식비": "semi",
    "마트": "semi",
    "마트/장보기": "semi",
    "커리어": "semi",
    "경조사": "semi",
    # 재량 (절약가능)
    "카페/간식": "discretionary",
    "간식": "discretionary",
    "데이트": "discretionary",
    "친구": "discretionary",
    "외식": "discretionary",
    "배달": "discretionary",
    "쇼핑": "discretionary",
    "패션/잡화": "discretionary",
    "문화/여가": "discretionary",
    "여행": "discretionary",
    "구독": "discretionary",
    "취미": "discretionary",
    "술/유흥": "discretionary",
    "기타": "discretionary",
}

# 절약가능 비율: 재량으로 환산할 때 카테고리 타입별로 얼마나 줄일 수 있다고 볼지
SAVABLE_RATIO = {"essential": 0.0, "semi": 0.5, "discretionary": 1.0}

# ─────────────────────────────────────────────────────────────────────────────
# 지출 가이드 (자산증식 관점의 '월 소득 대비' 권장 비율)
# ─────────────────────────────────────────────────────────────────────────────
# 합계 55.3% → 나머지 44.7%가 저축/투자 목표 몫.
BUDGET_GUIDE = {
    "식비": 0.20,
    "주거비": 0.10,
    "문화/레저/유흥": 0.07,
    "쇼핑/생필품": 0.07,
    "명절/여행/이벤트/가족": 0.07,
    "교통/고정비": 0.043,
}

# 가이드 버킷이 표시될 순서
GUIDE_ORDER = list(BUDGET_GUIDE.keys())

# 가이드에 속하지 않는 나머지 → '유동 지출' 로 묶는다.
OTHER_BUCKET = "유동 지출"

# CSV/엑셀 카테고리 → 가이드 버킷 매핑. 매핑에 없는 카테고리는 OTHER_BUCKET(유동 지출) 으로.
GUIDE_BUCKET = {
    # 식비
    "식비": "식비", "간식": "식비", "카페/간식": "식비", "카페": "식비", "외식": "식비",
    "배달": "식비", "마트": "식비", "마트/장보기": "식비",
    # 주거비 (주거 + 공과금/관리비 등 주거 부대비용)
    "월세": "주거비", "관리비": "주거비", "주거": "주거비", "주거/통신": "주거비",
    "공과금": "주거비",
    # 문화/레저/유흥
    "문화/여가": "문화/레저/유흥", "문화": "문화/레저/유흥", "술/유흥": "문화/레저/유흥",
    "취미": "문화/레저/유흥", "데이트": "문화/레저/유흥", "친구": "문화/레저/유흥",
    # 쇼핑/생필품 (생활 밀착 소비·개인관리 포함)
    "쇼핑": "쇼핑/생필품", "패션/잡화": "쇼핑/생필품", "생필품": "쇼핑/생필품", "생활": "쇼핑/생필품",
    "미용": "쇼핑/생필품", "헤어": "쇼핑/생필품", "해어": "쇼핑/생필품", "세탁": "쇼핑/생필품",
    # 명절/여행/이벤트/가족
    "경조사": "명절/여행/이벤트/가족", "여행": "명절/여행/이벤트/가족", "가족": "명절/여행/이벤트/가족",
    # 교통/고정비 (교통 + 통신 등 고정비)
    "교통": "교통/고정비", "교통비": "교통/고정비", "핸드폰": "교통/고정비", "통신": "교통/고정비",
}

# ─────────────────────────────────────────────────────────────────────────────
# 성장형 vs 소모성 분류 (투자 가능액 극대화 관점)
# ─────────────────────────────────────────────────────────────────────────────
#   growth   : 미래의 소득·역량·자산으로 환원될 수 있는 '생산적' 지출
#              (투자·교육·자기계발·커리어·건강관리) → 늘려야 할 지출
#   value    : 소모적이지만 삶의 질·관계·경험에 중요한 '가치소비'
#              (여행·데이트·가족·친구·문화) → 무리해서 줄이지 않음(완충)
#   wasteful : 즉시 소모되고 줄여도 삶의 질 영향이 작은 '소모성' 지출
#              (간식·카페·배달·외식·술/유흥·쇼핑) → 절감 1순위
#   neutral  : 생존/생활에 필요한 필수·기본 지출 (주거·통신·교통·기본식비·의료)
GROWTH_TYPE = {
    # 성장형
    "커리어": "growth", "교육": "growth", "자기계발": "growth", "도서": "growth",
    "강의": "growth", "건강": "growth", "운동": "growth", "투자": "growth",
    # 가치소비 (삶의 질·관계·경험 — 일반 소모성보다 덜 페널티)
    "여행": "value", "데이트": "value", "가족": "value", "친구": "value",
    "문화": "value", "문화/여가": "value", "취미": "value",
    # 소모성 (즉흥·습관 — 절감 1순위)
    "간식": "wasteful", "카페/간식": "wasteful", "카페": "wasteful", "배달": "wasteful",
    "외식": "wasteful", "술/유흥": "wasteful", "쇼핑": "wasteful", "패션/잡화": "wasteful",
}

GROWTH_LABEL = {
    "growth": "성장형(투자·교육·자기계발)",
    "value": "가치소비(여행·데이트·관계)",
    "wasteful": "소모성(습관·즉흥)",
    "neutral": "필수·생활",
}

# 표시·집계 순서
GROWTH_ORDER = ["growth", "value", "wasteful", "neutral"]

# 가치소비 우선순위 (앞일수록 더 중요 — 가장 나중에 절감 고려). 사용자 정의 순서.
VALUE_PRIORITY = ["가족", "데이트", "친구", "여행", "문화", "문화/여가", "취미"]


def growth_type(category: str) -> str:
    return GROWTH_TYPE.get(category, "neutral")


@dataclass
class AnalysisConfig:
    """투자 시뮬레이션 파라미터."""

    annual_return: float = 0.07   # 연 기대수익률 (기본 7%)
    horizon_years: int = 10       # 투자 기간 (년)
    save_rate: float = 0.5        # 절약가능액 중 실제 투자로 돌릴 비율


# ─────────────────────────────────────────────────────────────────────────────
# 데이터 로딩 / 정규화
# ─────────────────────────────────────────────────────────────────────────────
def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """헤더를 표준 영문 컬럼명으로 변환한다."""
    renamed = {}
    for col in df.columns:
        key = str(col).strip()
        if key in COLUMN_ALIASES:
            renamed[col] = COLUMN_ALIASES[key]
        else:
            renamed[col] = key.lower()
    return df.rename(columns=renamed)


def _parse_dates(series: pd.Series, base_month: str | None = None) -> pd.Series:
    """날짜 컬럼을 datetime으로 변환한다.

    일반 날짜(2025-06-15)는 그대로 파싱하고, '일'만 있는 가계부 양식(1, 2, 3…)은
    base_month(YYYY-MM 기준 월)의 해당 일자로 변환한다. base_month가 없으면 오늘
    기준 월을 사용한다.
    """
    s = series.astype(str).str.strip()
    nums = pd.to_numeric(s, errors="coerce")

    # 값이 대부분 1~31 정수면 '일(day-of-month)' 양식으로 간주
    valid = nums.dropna()
    is_day_only = (
        len(valid) > 0
        and nums.notna().mean() > 0.8
        and valid.between(1, 31).all()
    )

    if is_day_only:
        if base_month:
            ym = pd.Timestamp(base_month + "-01")
        else:
            today = pd.Timestamp.today()
            ym = pd.Timestamp(year=today.year, month=today.month, day=1)
        return nums.apply(
            lambda d: ym + pd.Timedelta(days=int(d) - 1) if pd.notna(d) else pd.NaT
        )

    return pd.to_datetime(s, errors="coerce")


def validate_and_clean(df: pd.DataFrame, base_month: str | None = None) -> pd.DataFrame:
    """필수 컬럼 검증 후 타입 정리. 문제가 있으면 ValueError를 던진다.

    base_month: 날짜가 '일'만 있는 가계부 양식일 때 기준 연·월(예: '2026-06').
    """
    df = normalize_columns(df)

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(
            f"필수 컬럼이 없습니다: {', '.join(missing)}\n"
            f"필요한 컬럼: {', '.join(REQUIRED_COLUMNS)} "
            f"(선택: {', '.join(OPTIONAL_COLUMNS)})"
        )

    df = df.copy()
    df["date"] = _parse_dates(df["date"], base_month)

    # 금액: 통화기호(₩)/콤마/원/공백 제거 후 숫자화
    df["amount"] = (
        df["amount"].astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("₩", "", regex=False)
        .str.replace("원", "", regex=False)
        .str.replace("\xa0", "", regex=False)  # non-breaking space
        .str.strip()
    )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")

    df["category"] = df["category"].astype(str).str.strip()
    for opt in OPTIONAL_COLUMNS:
        if opt not in df.columns:
            df[opt] = ""
        else:
            df[opt] = df[opt].astype(str).str.strip()

    # 유효하지 않은 행 제거 (날짜/금액 결측)
    df = df.dropna(subset=["date", "amount"])
    # 환불/입금 등 음수는 지출 분석에서 제외 (양수 지출만)
    df = df[df["amount"] > 0].reset_index(drop=True)

    if df.empty:
        raise ValueError("유효한 지출 데이터가 없습니다. 날짜/금액 컬럼을 확인하세요.")

    df["type"] = df["category"].map(CATEGORY_TYPE).fillna("discretionary")
    df["month"] = df["date"].dt.to_period("M").astype(str)
    df["weekday"] = df["date"].dt.dayofweek  # 0=월
    return df


# ─────────────────────────────────────────────────────────────────────────────
# 엑셀(.xlsx) 다중 시트 로딩 — 시트마다 한 달치 지출 내역
# ─────────────────────────────────────────────────────────────────────────────
_MONTH_SHEET_RE = re.compile(r"^\s*(\d{1,2})\s*월\s*$")
_STD_EXCEL_COLS = ["날짜", "타입", "카테고리", "항목", "가격"]


def read_excel(src, base_year: int = 2026) -> tuple[pd.DataFrame, float | None, dict]:
    """월별 시트가 있는 엑셀을 읽어 (지출 DataFrame, 월평균 소득 추정치, 정보) 를 반환한다.

    - '1월', '2월'… 형식의 시트를 모두 찾아 거래 내역을 합친다.
      각 시트의 날짜('일'만 표기)는 base_year + 해당 월로 변환한다.
    - '자산' 시트가 있으면 근로소득+수동수익으로 월평균 소득을 추정해 함께 반환한다.
    - info = {"months_used": [...], "months_skipped": [...]} 로 처리 결과를 알린다.
    """
    xl = pd.ExcelFile(src)
    income = _excel_income(xl)

    frames = []
    used_months, skipped = [], []
    for sheet in xl.sheet_names:
        mt = _MONTH_SHEET_RE.match(str(sheet))
        if not mt:
            continue
        month = int(mt.group(1))
        raw = xl.parse(sheet)

        # 첫 컬럼 헤더가 비어(Unnamed) 있고 나머지 표준컬럼이 있으면 날짜로 간주
        if "날짜" not in raw.columns and len(raw.columns):
            first = raw.columns[0]
            if str(first).startswith("Unnamed") and {"카테고리", "가격"} <= set(raw.columns):
                raw = raw.rename(columns={first: "날짜"})

        cols = [c for c in _STD_EXCEL_COLS if c in raw.columns]
        # 최소한 날짜/카테고리/가격이 있어야 거래 시트로 인정
        if not {"날짜", "카테고리", "가격"} <= set(cols):
            skipped.append(f"{month}월")
            continue
        try:
            clean = validate_and_clean(raw[cols], base_month=f"{base_year}-{month:02d}")
        except ValueError:
            skipped.append(f"{month}월")
            continue
        frames.append(clean)
        used_months.append(month)

    if not frames:
        raise ValueError(
            "월별 시트('1월','2월'…)에서 유효한 지출 데이터를 찾지 못했습니다. "
            "각 시트에 날짜·카테고리·가격 컬럼이 있는지 확인하세요."
        )

    df = pd.concat(frames, ignore_index=True).sort_values("date").reset_index(drop=True)
    info = {
        "months_used": [f"{mm}월" for mm in sorted(used_months)],
        "months_skipped": skipped,
    }
    return df, income, info


def _excel_income(xl: pd.ExcelFile) -> float | None:
    """'자산' 시트에서 근로소득+수동수익의 월평균을 추정한다. 없으면 None."""
    if "자산" not in xl.sheet_names:
        return None
    try:
        a = xl.parse("자산", header=0)
    except Exception:
        return None
    if a.empty:
        return None
    a = a.set_index(a.columns[0])
    income_rows = [r for r in ("근로소득", "수동수익") if r in a.index]
    if not income_rows:
        return None

    month_cols = [c for c in a.columns if _MONTH_SHEET_RE.match(str(c))]
    monthly = []
    for c in month_cols:
        vals = pd.to_numeric(a.loc[income_rows, c], errors="coerce").fillna(0.0)
        total = float(vals.sum())
        if total > 0:
            monthly.append(total)
    if not monthly:
        return None
    return sum(monthly) / len(monthly)


# ─────────────────────────────────────────────────────────────────────────────
# 핵심 지표
# ─────────────────────────────────────────────────────────────────────────────
def summary_metrics(df: pd.DataFrame) -> dict:
    """총지출, 일평균, 월평균, 기간 등 핵심 요약."""
    total = float(df["amount"].sum())
    n_days = max((df["date"].max() - df["date"].min()).days + 1, 1)
    n_months = df["month"].nunique()
    return {
        "total": total,
        "count": int(len(df)),
        "start": df["date"].min(),
        "end": df["date"].max(),
        "n_days": n_days,
        "n_months": n_months,
        "daily_avg": total / n_days,
        "monthly_avg": total / max(n_months, 1),
        "avg_txn": total / max(len(df), 1),
    }


def by_category(df: pd.DataFrame) -> pd.DataFrame:
    """카테고리별 합계/건수/비중."""
    g = (
        df.groupby("category")
        .agg(amount=("amount", "sum"), count=("amount", "size"))
        .reset_index()
        .sort_values("amount", ascending=False)
    )
    g["share"] = g["amount"] / g["amount"].sum()
    g["type"] = g["category"].map(CATEGORY_TYPE).fillna("discretionary")
    return g


def by_month(df: pd.DataFrame) -> pd.DataFrame:
    """월별 지출 추이."""
    g = (
        df.groupby("month")
        .agg(amount=("amount", "sum"), count=("amount", "size"))
        .reset_index()
        .sort_values("month")
    )
    return g


# ─────────────────────────────────────────────────────────────────────────────
# 기간별 소비 추이 (1 / 3 / 6 / 12개월)
# ─────────────────────────────────────────────────────────────────────────────
# 기간(개월) → (라벨, 추이 그래프 단위)
PERIOD_OPTIONS = {
    1: ("최근 1개월", "D"),    # 일별
    3: ("최근 3개월", "W"),    # 주별
    6: ("최근 6개월", "M"),    # 월별
    12: ("최근 1년", "M"),     # 월별
    None: ("전체 기간", "M"),  # 월별
}


def window_slice(df: pd.DataFrame, months: int | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """최근 months개월 구간과 그 직전 동일 구간을 잘라 (current, previous) 로 반환한다.

    months 가 None 이면 current=전체, previous=빈 프레임.
    기준점은 데이터의 마지막 날짜.
    """
    end = df["date"].max()
    if months is None:
        return df.copy(), df.iloc[0:0].copy()

    start = end - pd.DateOffset(months=months)
    prev_start = end - pd.DateOffset(months=2 * months)
    current = df[(df["date"] > start) & (df["date"] <= end)].copy()
    previous = df[(df["date"] > prev_start) & (df["date"] <= start)].copy()
    return current, previous


def trend_series(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    """지정 단위(freq: 'D'/'W'/'M')로 지출 합계·건수 시계열을 만든다."""
    if df.empty:
        return pd.DataFrame(columns=["period", "amount", "count"])
    resample_freq = {"D": "D", "W": "W", "M": "ME"}.get(freq, freq)
    g = (
        df.set_index("date")
        .resample(resample_freq)["amount"]
        .agg(amount="sum", count="size")
        .reset_index()
    )
    if freq == "M":
        g["period"] = g["date"].dt.strftime("%Y-%m")
    elif freq == "W":
        g["period"] = g["date"].dt.strftime("%m-%d") + "주"
    else:  # 'D'
        g["period"] = g["date"].dt.strftime("%m-%d")
    return g[["period", "amount", "count"]]


def trend_summary(df: pd.DataFrame, months: int | None) -> dict:
    """기간별 추이 요약: 현재 구간 지표 + 직전 동기간 대비 증감."""
    label, freq = PERIOD_OPTIONS[months]
    current, previous = window_slice(df, months)

    cur_total = float(current["amount"].sum())
    prev_total = float(previous["amount"].sum())
    n_days = max((current["date"].max() - current["date"].min()).days + 1, 1) if not current.empty else 1

    if prev_total > 0:
        change = (cur_total - prev_total) / prev_total
    else:
        change = None  # 직전 데이터 없음 → 비교 불가

    return {
        "label": label,
        "freq": freq,
        "current": current,
        "total": cur_total,
        "count": int(len(current)),
        "daily_avg": cur_total / n_days,
        "prev_total": prev_total,
        "change": change,
        "series": trend_series(current, freq),
    }


def by_type(df: pd.DataFrame) -> pd.DataFrame:
    """필수/세미/재량 타입별 집계."""
    label = {"essential": "필수 고정", "semi": "준필수(식비 등)", "discretionary": "재량 지출"}
    g = (
        df.groupby("type")
        .agg(amount=("amount", "sum"))
        .reindex(["essential", "semi", "discretionary"])
        .fillna(0.0)
        .reset_index()
    )
    g["label"] = g["type"].map(label)
    g["share"] = g["amount"] / g["amount"].sum()
    return g


def top_merchants(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """가맹점별 지출 상위 N. merchant 가 비어있으면 빈 프레임."""
    if df["merchant"].replace("", np.nan).dropna().empty:
        return pd.DataFrame(columns=["merchant", "amount", "count"])
    g = (
        df[df["merchant"] != ""]
        .groupby("merchant")
        .agg(amount=("amount", "sum"), count=("amount", "size"))
        .reset_index()
        .sort_values("amount", ascending=False)
        .head(n)
    )
    return g


# ─────────────────────────────────────────────────────────────────────────────
# 지출 가이드 비교 (월 소득 대비 권장 비율 vs 실제)
# ─────────────────────────────────────────────────────────────────────────────
def budget_comparison(df: pd.DataFrame, monthly_income: float) -> dict:
    """월 소득 대비 가이드 비율과 실제(월 평균) 지출을 비교한다.

    반환:
      rows   : 버킷별 [bucket, target_ratio, target_amt, actual_amt,
               actual_ratio, diff, over] (diff>0 이면 목표 초과)
      total_spend_monthly : 월 평균 총지출
      spend_ratio         : 총지출 / 소득
      savings             : 소득 - 총지출 (월 저축여력)
      savings_ratio       : 저축 / 소득
      target_savings_ratio: 1 - 가이드 합계 (권장 저축률)
      other_amt           : 목표 미지정 버킷 월 평균 지출
    """
    metrics = summary_metrics(df)
    n_months = max(metrics["n_months"], 1)

    bucket = df["category"].map(GUIDE_BUCKET).fillna(OTHER_BUCKET)
    monthly_by_bucket = (df.assign(bucket=bucket)
                         .groupby("bucket")["amount"].sum() / n_months)

    rows = []
    for b in GUIDE_ORDER:
        target_ratio = BUDGET_GUIDE[b]
        target_amt = monthly_income * target_ratio
        actual_amt = float(monthly_by_bucket.get(b, 0.0))
        rows.append({
            "bucket": b,
            "target_ratio": target_ratio,
            "target_amt": target_amt,
            "actual_amt": actual_amt,
            "actual_ratio": actual_amt / monthly_income if monthly_income else 0.0,
            "diff": actual_amt - target_amt,
            "over": actual_amt > target_amt,
        })

    other_amt = float(monthly_by_bucket.get(OTHER_BUCKET, 0.0))
    total_spend = float(monthly_by_bucket.sum())
    savings = monthly_income - total_spend

    return {
        "rows": rows,
        "monthly_income": monthly_income,
        "total_spend_monthly": total_spend,
        "spend_ratio": total_spend / monthly_income if monthly_income else 0.0,
        "savings": savings,
        "savings_ratio": savings / monthly_income if monthly_income else 0.0,
        "target_savings_ratio": 1 - sum(BUDGET_GUIDE.values()),
        "other_amt": other_amt,
        "n_months": n_months,
    }


def guide_insights(cmp: dict) -> list[str]:
    """가이드 비교 결과를 자연어 코칭 멘트로."""
    out: list[str] = []
    income = cmp["monthly_income"]

    # 저축률 평가 (자산증식의 핵심)
    sr, tsr = cmp["savings_ratio"], cmp["target_savings_ratio"]
    if sr >= tsr:
        out.append(
            f"✅ 월 저축여력이 소득의 **{sr*100:.0f}%**(약 {cmp['savings']:,.0f}원)로 "
            f"목표 저축률 {tsr*100:.0f}%를 **달성**했습니다. 자산증식 궤도에 잘 올라 있어요."
        )
    elif cmp["savings"] < 0:
        out.append(
            f"🚨 지출이 소득을 **초과**(저축률 {sr*100:.0f}%)하고 있습니다. "
            "초과 버킷부터 줄여 적자 구조를 먼저 해소해야 합니다."
        )
    else:
        gap = (tsr - sr) * income
        out.append(
            f"⚠️ 현재 저축률 **{sr*100:.0f}%**로 목표 {tsr*100:.0f}%까지 "
            f"월 **{gap:,.0f}원** 부족합니다. 아래 초과 버킷을 줄이면 메울 수 있어요."
        )

    # 초과 버킷 Top
    over = sorted([r for r in cmp["rows"] if r["over"]],
                  key=lambda r: r["diff"], reverse=True)
    if over:
        names = ", ".join(
            f"{r['bucket']}(+{r['diff']:,.0f}원, 목표 {r['target_ratio']*100:.0f}%→실제 {r['actual_ratio']*100:.0f}%)"
            for r in over[:3]
        )
        out.append(f"🔺 목표를 초과한 버킷: {names}")
    else:
        out.append("👍 모든 가이드 버킷이 목표 비율 이내입니다.")

    # 잘 지킨 버킷
    under = [r for r in cmp["rows"] if not r["over"] and r["actual_amt"] > 0]
    if under:
        best = min(under, key=lambda r: r["actual_ratio"] / r["target_ratio"] if r["target_ratio"] else 1)
        out.append(
            f"🟢 {best['bucket']}는 목표({best['target_ratio']*100:.0f}%) 대비 "
            f"{best['actual_ratio']*100:.0f}%로 잘 관리되고 있습니다."
        )

    # 유동 지출 환기 → 투자·성장 전환이 목표
    if cmp["other_amt"] > 0:
        out.append(
            f"🎯 가이드에 안 잡힌 **유동 지출**(대출이자·교육·의료·구독 등)이 월 "
            f"**{cmp['other_amt']:,.0f}원**입니다. 이 중 줄일 수 있는 부분은 "
            "투자·성장형 소비로 옮기는 것이 목표예요."
        )
    return out


# ─────────────────────────────────────────────────────────────────────────────
# 성장형/소모성 분석 + 개선 제안 (투자 가능액 극대화)
# ─────────────────────────────────────────────────────────────────────────────
def growth_breakdown(df: pd.DataFrame) -> pd.DataFrame:
    """성장형/가치소비/소모성/필수 타입별 월평균 지출·비중."""
    n_months = max(summary_metrics(df)["n_months"], 1)
    g = df["category"].map(GROWTH_TYPE).fillna("neutral")
    by = df.assign(gtype=g).groupby("gtype")["amount"].sum()
    total = float(by.sum())
    rows = []
    for t in GROWTH_ORDER:
        amt = float(by.get(t, 0.0))
        rows.append({
            "gtype": t,
            "label": GROWTH_LABEL[t],
            "monthly": amt / n_months,
            "total": amt,
            "share": amt / total if total else 0.0,
        })
    return pd.DataFrame(rows)


def wasteful_targets(df: pd.DataFrame, n: int = 6) -> dict:
    """소모성 지출의 절감 후보: 카테고리·가맹점 상위 N (월평균)."""
    n_months = max(summary_metrics(df)["n_months"], 1)
    mask = df["category"].map(GROWTH_TYPE).fillna("neutral") == "wasteful"
    w = df[mask]
    cats = (w.groupby("category")["amount"].agg(["sum", "size"])
            .assign(monthly=lambda x: x["sum"] / n_months)
            .sort_values("sum", ascending=False).head(n).reset_index())
    if w["merchant"].replace("", np.nan).dropna().empty:
        merch = pd.DataFrame(columns=["merchant", "sum", "size", "monthly"])
    else:
        merch = (w[w["merchant"] != ""].groupby("merchant")["amount"].agg(["sum", "size"])
                 .assign(monthly=lambda x: x["sum"] / n_months)
                 .sort_values("sum", ascending=False).head(n).reset_index())
    return {"categories": cats, "merchants": merch, "n_months": n_months}


def improvement_plan(
    df: pd.DataFrame, cfg: AnalysisConfig, monthly_income: float | None, cut_rate: float
) -> dict:
    """소모성 지출의 cut_rate 만큼을 줄여 투자로 돌렸을 때의 효과를 계산한다.

    투자 가능액 극대화가 목표: '현재 투자재원 + 절감액' 을 새 월투자액으로 본다.
    """
    gb = growth_breakdown(df)
    row = {r["gtype"]: r for r in gb.to_dict("records")}
    wasteful_m = row["wasteful"]["monthly"]
    growth_m = row["growth"]["monthly"]
    value_m = row["value"]["monthly"]

    cut = wasteful_m * cut_rate                       # 매월 절감액(소모성만 대상)
    base_proj = investment_projection(df, cfg, monthly_income)
    cur_invest = base_proj["monthly_invest"]          # 현재 월 투자액
    new_invest = cur_invest + cut                     # 절감분을 모두 투자에 추가

    fv_cut = future_value(cut, cfg.annual_return, cfg.horizon_years)        # 절감분만의 미래가치
    fv_new = future_value(new_invest, cfg.annual_return, cfg.horizon_years)  # 합산 미래가치
    fv_now = base_proj["future_value"]

    return {
        "wasteful_monthly": wasteful_m,
        "growth_monthly": growth_m,
        "value_monthly": value_m,
        "growth_share": row["growth"]["share"],
        "value_share": row["value"]["share"],
        "wasteful_share": row["wasteful"]["share"],
        "cut_rate": cut_rate,
        "cut_monthly": cut,
        "cut_yearly": cut * 12,
        "cur_invest": cur_invest,
        "new_invest": new_invest,
        "fv_now": fv_now,
        "fv_new": fv_new,
        "fv_cut": fv_cut,
        "fv_gain": fv_new - fv_now,    # 절감→투자로 늘어나는 미래자산
        "horizon_years": cfg.horizon_years,
        "annual_return": cfg.annual_return,
    }


def improvement_insights(df: pd.DataFrame, plan: dict) -> list[str]:
    """소모성 절감·성장형 전환 관점의 실행 제안."""
    out: list[str] = []

    # 0) 제품의 지향점 (북극성)
    out.append(
        "🎯 **지향점**: 즉흥적 소모성 지출을 줄여 그 돈을 **투자와 성장형 소비"
        "(교육·자기계발)**로 옮기는 것이 목표입니다. 가치소비(여행·데이트 등)는 지킵니다."
    )

    # 1) 소모성 규모 + 절감 효과 (핵심)
    out.append(
        f"💸 소모성(즉흥·습관) 지출이 월 **{plan['wasteful_monthly']:,.0f}원**"
        f"(전체의 {plan['wasteful_share']*100:.0f}%)입니다. "
        f"이 중 {plan['cut_rate']*100:.0f}%(월 **{plan['cut_monthly']:,.0f}원**, "
        f"연 {plan['cut_yearly']:,.0f}원)만 줄여 투자하면 "
        f"{plan['horizon_years']}년 후 자산이 **+{plan['fv_gain']:,.0f}원** 늘어납니다."
    )

    # 2) 절감 1순위 후보
    tgt = wasteful_targets(df, n=3)
    if not tgt["categories"].empty:
        names = ", ".join(
            f"{r['category']}(월 {r['monthly']:,.0f}원)"
            for _, r in tgt["categories"].iterrows()
        )
        out.append(f"✂️ 절감 1순위: {names} — 여기부터 줄이면 효과가 큽니다.")
    if not tgt["merchants"].empty:
        top = tgt["merchants"].iloc[0]
        out.append(
            f"🔁 가장 자주 쓴 소모성 가맹점은 **{top['merchant']}**"
            f"({int(top['size'])}회, 월 {top['monthly']:,.0f}원) — 반복 결제를 점검하세요."
        )

    # 3) 가치소비는 보호 (우선순위: 가족 > 데이트 > 친구·여행)
    if plan["value_monthly"] > 0:
        n_months = max(summary_metrics(df)["n_months"], 1)
        vmask = df["category"].map(GROWTH_TYPE).fillna("neutral") == "value"
        vcat = (df[vmask].groupby("category")["amount"].sum() / n_months)
        order = {c: i for i, c in enumerate(VALUE_PRIORITY)}
        items = sorted(vcat.items(), key=lambda kv: order.get(kv[0], 99))
        listed = ", ".join(f"{c} 월 {amt:,.0f}원" for c, amt in items[:4])
        out.append(
            f"💖 가치소비는 월 {plan['value_monthly']:,.0f}원"
            f"(전체 {plan['value_share']*100:.0f}%) — 삶에 중요한 항목이라 지킵니다. "
            f"중요도는 **가족 > 데이트 > 친구·여행** 순({listed})이며, "
            "줄일 땐 즉흥적 소모성부터, 가치소비는 가장 마지막에 고려하세요."
        )

    # 4) 성장형 지출 방향 제시
    gshare = plan["growth_share"]
    if gshare < 0.10:
        out.append(
            f"🌱 성장형(투자·교육·자기계발) 지출은 월 {plan['growth_monthly']:,.0f}원"
            f"(전체 {gshare*100:.0f}%)로 적습니다. 줄인 소모성의 일부를 "
            "교육·자기계발로 옮기면 미래 소득 자체를 키울 수 있어요."
        )
    else:
        out.append(
            f"🌱 성장형 지출이 월 {plan['growth_monthly']:,.0f}원(전체 {gshare*100:.0f}%)으로 "
            "건강한 편입니다. 이 비중을 유지·확대하세요."
        )

    return out


# ─────────────────────────────────────────────────────────────────────────────
# 투자 / 자산증식 관점 분석
# ─────────────────────────────────────────────────────────────────────────────
def savable_monthly(df: pd.DataFrame) -> float:
    """월 평균 '절약가능액' 추정.

    카테고리 타입별 절약가능 비율(SAVABLE_RATIO)을 적용해 월 환산한다.
    """
    metrics = summary_metrics(df)
    by_t = df.groupby("type")["amount"].sum()
    savable_total = sum(
        by_t.get(t, 0.0) * ratio for t, ratio in SAVABLE_RATIO.items()
    )
    months = max(metrics["n_months"], 1)
    return savable_total / months


def future_value(monthly_invest: float, annual_return: float, years: int) -> float:
    """매월 일정액 적립식 투자의 미래가치 (월복리)."""
    r = annual_return / 12.0
    n = years * 12
    if r == 0:
        return monthly_invest * n
    return monthly_invest * (((1 + r) ** n - 1) / r)


def investment_projection(
    df: pd.DataFrame, cfg: AnalysisConfig, monthly_income: float | None = None
) -> dict:
    """투자 재원을 적립 투자했을 때의 미래가치 시뮬레이션.

    monthly_income 이 주어지면 투자 재원을 **월 저축액(소득−월평균지출)** 으로 잡고,
    없으면(0/None) 기존처럼 **절약가능액 추정치** 를 재원으로 쓴다.
    cfg.save_rate 는 그 재원 중 실제 투자로 돌릴 비율.
    """
    metrics = summary_metrics(df)
    monthly_spend = metrics["monthly_avg"]

    if monthly_income and monthly_income > 0:
        base = max(monthly_income - monthly_spend, 0.0)  # 월 저축액(음수면 0)
        base_mode = "savings"
    else:
        base = savable_monthly(df)
        base_mode = "savable"

    monthly_invest = base * cfg.save_rate
    fv = future_value(monthly_invest, cfg.annual_return, cfg.horizon_years)
    principal = monthly_invest * cfg.horizon_years * 12
    return {
        "base_mode": base_mode,          # 'savings'(소득기반) / 'savable'(절약가능액)
        "base": base,                    # 투자 재원(월)
        "savable_monthly": savable_monthly(df),
        "monthly_spend": monthly_spend,  # 월 평균 지출
        "monthly_income": monthly_income or 0.0,
        "monthly_invest": monthly_invest,
        "horizon_years": cfg.horizon_years,
        "annual_return": cfg.annual_return,
        "principal": principal,        # 원금 합계
        "future_value": fv,            # 미래가치
        "gain": fv - principal,        # 투자수익
    }


def spending_health_score(df: pd.DataFrame) -> dict:
    """소비 건전성 점수 (0~100, 높을수록 자산증식에 유리).

    구성:
      - 재량지출 비중이 낮을수록 가점
      - 소액 잦은 습관성 지출(카페/배달/구독) 비중이 낮을수록 가점
      - 월별 지출 변동성이 낮을수록(예측가능) 가점
    """
    type_share = df.groupby("type")["amount"].sum()
    total = type_share.sum()
    disc_share = type_share.get("discretionary", 0.0) / total if total else 0.0

    habit_cats = {"카페/간식", "배달", "구독", "술/유흥", "외식"}
    habit_share = df[df["category"].isin(habit_cats)]["amount"].sum() / total if total else 0.0

    monthly = by_month(df)["amount"]
    cv = monthly.std() / monthly.mean() if len(monthly) > 1 and monthly.mean() else 0.0

    # 각 항목을 0~1 페널티로 환산 후 가중합 → 점수
    disc_pen = min(disc_share / 0.5, 1.0)     # 재량 50% 이상이면 최대 페널티
    habit_pen = min(habit_share / 0.3, 1.0)   # 습관성 30% 이상이면 최대 페널티
    cv_pen = min(cv / 0.5, 1.0)               # 변동계수 0.5 이상이면 최대 페널티

    penalty = 0.5 * disc_pen + 0.3 * habit_pen + 0.2 * cv_pen
    score = round((1 - penalty) * 100)

    if score >= 75:
        grade, comment = "A", "지출 구조가 매우 건전합니다. 절약분을 꾸준히 투자에 배분하기 좋은 상태예요."
    elif score >= 60:
        grade, comment = "B", "양호합니다. 재량 지출 일부만 조정해도 투자 여력이 크게 늘어납니다."
    elif score >= 45:
        grade, comment = "C", "재량/습관성 지출 비중이 다소 높습니다. 상위 카테고리부터 줄여보세요."
    else:
        grade, comment = "D", "지출이 재량/습관성에 치우쳐 있습니다. 고정비 점검과 예산 설정이 필요합니다."

    return {
        "score": score,
        "grade": grade,
        "comment": comment,
        "disc_share": disc_share,
        "habit_share": habit_share,
        "cv": cv,
    }


def insights(
    df: pd.DataFrame, cfg: AnalysisConfig, monthly_income: float | None = None
) -> list[str]:
    """자연어 인사이트 목록 (투자/자산증식 관점)."""
    out: list[str] = []
    cat = by_category(df)
    metrics = summary_metrics(df)
    proj = investment_projection(df, cfg, monthly_income)
    health = spending_health_score(df)

    # 1) 최대 지출 카테고리
    if not cat.empty:
        top = cat.iloc[0]
        out.append(
            f"가장 큰 지출은 **{top['category']}** 으로 전체의 "
            f"**{top['share']*100:.0f}%**({top['amount']:,.0f}원) 를 차지합니다."
        )

    # 2) 재량 지출 비중
    disc = health["disc_share"]
    out.append(
        f"재량(절약가능) 지출 비중은 **{disc*100:.0f}%** 입니다. "
        + ("고정비 중심의 안정적 구조예요." if disc < 0.35 else "이 부분이 투자 재원의 핵심 후보입니다.")
    )

    # 3) 습관성 지출
    habit_cats = {"카페/간식", "배달", "구독", "술/유흥", "외식"}
    habit_amt = df[df["category"].isin(habit_cats)]["amount"].sum()
    if habit_amt > 0:
        out.append(
            f"카페·배달·구독·외식 등 습관성 지출이 월 평균 "
            f"**{habit_amt/max(metrics['n_months'],1):,.0f}원** 발생합니다. "
            "작지만 반복되는 지출이라 투자 전환 효과가 큽니다."
        )

    # 4) 투자 환산 (핵심 메시지) — 소득 입력 여부에 따라 재원 표현이 달라짐
    if proj["base_mode"] == "savings":
        src = (
            f"월 저축액(소득 {proj['monthly_income']:,.0f}원 − 지출 "
            f"{proj['monthly_spend']:,.0f}원 = **{proj['base']:,.0f}원**)"
        )
        if proj["base"] <= 0:
            out.append(
                "🚨 월 지출이 소득과 같거나 많아 저축액이 없습니다. "
                "먼저 지출을 줄여 투자 재원을 만들어야 합니다."
            )
            src = None
    else:
        src = f"절약가능액 **{proj['base']:,.0f}원**"

    if src is not None:
        out.append(
            f"{src}의 {cfg.save_rate*100:.0f}%(월 **{proj['monthly_invest']:,.0f}원**)를 "
            f"연 {cfg.annual_return*100:.0f}% 수익률로 {cfg.horizon_years}년 투자하면 "
            f"**{proj['future_value']:,.0f}원**(원금 {proj['principal']:,.0f}원 + 수익 "
            f"{proj['gain']:,.0f}원)이 됩니다."
        )

    # 5) 건전성 코멘트
    out.append(f"소비 건전성 등급 **{health['grade']}**({health['score']}점): {health['comment']}")

    return out
