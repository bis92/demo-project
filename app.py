"""소비 지출 분석 MVP — Streamlit 웹앱.

CSV 업로드 → 소비 패턴 분석 + 투자/자산증식 관점 인사이트.

    streamlit run app.py
"""

from __future__ import annotations

import io

import pandas as pd
import plotly.express as px
import streamlit as st

import analyzer as az

st.set_page_config(page_title="소비 분석 · 자산증식 코치", page_icon="💰", layout="wide")

TYPE_COLOR = {
    "essential": "#4C78A8",      # 필수 - 파랑
    "semi": "#F2A93B",           # 준필수 - 주황
    "discretionary": "#E45756",  # 재량 - 빨강
}


def won(x: float) -> str:
    return f"{x:,.0f}원"


# ─────────────────────────────────────────────────────────────────────────────
# 사이드바: 데이터 입력 + 투자 가정
# ─────────────────────────────────────────────────────────────────────────────
st.sidebar.title("💰 소비 분석 코치")
st.sidebar.caption("CSV 한 장으로 보는 소비 패턴 & 투자 여력")

uploaded = st.sidebar.file_uploader(
    "소비 내역 업로드 (CSV / Excel)", type=["csv", "xlsx"],
    help="CSV 한 장, 또는 월별 시트(1월·2월…)가 있는 엑셀(.xlsx) 모두 지원합니다.",
)
use_sample = st.sidebar.checkbox("샘플 데이터로 둘러보기", value=not uploaded)

st.sidebar.markdown("---")
st.sidebar.subheader("🎯 지출 가이드")
monthly_income = st.sidebar.number_input(
    "월 실수령 소득 (원)", min_value=0, value=3_000_000, step=100_000, format="%d",
    help="가이드 비율은 이 월 소득 대비로 비교합니다. 0이면 가이드 비교를 건너뜁니다.",
)

st.sidebar.markdown("---")
st.sidebar.subheader("📈 투자 가정")
annual_return = st.sidebar.slider("연 기대수익률 (%)", 1, 15, 7) / 100
horizon = st.sidebar.slider("투자 기간 (년)", 1, 30, 10)
save_rate = st.sidebar.slider(
    "투자 재원 중 투자 비율 (%)", 0, 100, 50,
    help="투자 재원(소득 입력 시 월 저축액, 미입력 시 절약가능액) 중 실제 투자로 돌릴 비율",
) / 100
cfg = az.AnalysisConfig(annual_return=annual_return, horizon_years=horizon, save_rate=save_rate)

st.sidebar.markdown("---")
base_month = st.sidebar.text_input(
    "기준 연·월 (날짜가 '일'만 있는 경우)",
    value="2026-06",
    help="가계부 양식처럼 날짜가 1, 2, 3… 처럼 '일'만 있을 때 이 연·월로 변환합니다. "
         "완전한 날짜(2026-06-15)면 무시됩니다. 엑셀(.xlsx)은 여기의 '연도'를 시트 월과 합쳐 사용합니다.",
)

st.sidebar.markdown("---")
with st.sidebar.expander("📋 CSV 형식 안내"):
    st.markdown(
        "**필수 컬럼**: `날짜`, `금액`, `카테고리`\n\n"
        "**선택 컬럼**: `가맹점`, `결제수단`, `메모`\n\n"
        "- 날짜: `2025-01-15` 형식\n"
        "- 금액: 숫자 (지출 양수)\n"
        "- 카테고리: 식비, 카페/간식, 쇼핑, 구독 등"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 데이터 로드
# ─────────────────────────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def load_csv(content: bytes, base_month: str) -> pd.DataFrame:
    raw = pd.read_csv(io.BytesIO(content))
    return az.validate_and_clean(raw, base_month=base_month or None)


@st.cache_data(show_spinner=False)
def load_excel(content: bytes, base_year: int):
    return az.read_excel(io.BytesIO(content), base_year=base_year)


def _base_year(bm: str) -> int:
    try:
        return int(str(bm)[:4])
    except (ValueError, TypeError):
        return 2026


df = None
err = None
excel_info = None      # 엑셀 처리 결과 {months_used, months_skipped}
excel_income = None    # 자산시트 추정 월소득
if uploaded is not None:
    try:
        if uploaded.name.lower().endswith(".xlsx"):
            df, excel_income, excel_info = load_excel(uploaded.getvalue(), _base_year(base_month))
        else:
            df = load_csv(uploaded.getvalue(), base_month)
    except Exception as e:  # noqa: BLE001 - 사용자에게 그대로 보여줌
        err = str(e)
elif use_sample:
    try:
        with open("sample_data.csv", "rb") as f:
            df = load_csv(f.read(), base_month)
    except FileNotFoundError:
        err = "sample_data.csv 가 없습니다. 터미널에서 `python generate_sample.py` 를 먼저 실행하세요."

st.title("소비 지출 분석 & 자산증식 코치")

if err:
    st.error(err)
    st.stop()

if df is None:
    st.info("👈 왼쪽에서 CSV를 업로드하거나 '샘플 데이터로 둘러보기'를 체크하세요.")
    st.stop()


# ─────────────────────────────────────────────────────────────────────────────
# 1. 핵심 요약
# ─────────────────────────────────────────────────────────────────────────────
m = az.summary_metrics(df)
proj = az.investment_projection(df, cfg, monthly_income)
health = az.spending_health_score(df)

st.caption(
    f"분석 기간: {m['start']:%Y-%m-%d} ~ {m['end']:%Y-%m-%d} "
    f"({m['n_months']}개월 · {m['count']}건)"
)

if excel_info is not None:
    msg = f"📑 엑셀 월별 시트 {len(excel_info['months_used'])}개 반영: {', '.join(excel_info['months_used'])}"
    if excel_info["months_skipped"]:
        msg += f" · 제외: {', '.join(excel_info['months_skipped'])}"
    st.success(msg)
    if excel_income:
        st.caption(
            f"💡 '자산' 시트 기준 월평균 소득 약 {won(excel_income)} 감지 — "
            f"가이드/자산증식 분석에 반영하려면 사이드바 '월 실수령 소득'에 입력하세요."
        )

c1, c2, c3, c4 = st.columns(4)
c1.metric("총 지출", won(m["total"]))
c2.metric("월 평균", won(m["monthly_avg"]))
c3.metric("일 평균", won(m["daily_avg"]))
c4.metric("소비 건전성", f"{health['grade']} · {health['score']}점")

st.markdown("---")


# ─────────────────────────────────────────────────────────────────────────────
# 2. 기간별 소비 추이 (1 / 3 / 6 / 12개월)
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("📅 기간별 소비 추이")

PERIOD_LABELS = {"1개월": 1, "3개월": 3, "6개월": 6, "1년": 12, "전체": None}
sel = st.radio("기간 선택", list(PERIOD_LABELS.keys()), index=2, horizontal=True)
months = PERIOD_LABELS[sel]

tr = az.trend_summary(df, months)
unit_label = {"D": "일별", "W": "주별", "M": "월별"}[tr["freq"]]

if tr["count"] == 0:
    st.info(f"{sel} 구간에 데이터가 없습니다. 더 짧은 기간을 선택해 보세요.")
else:
    pc1, pc2, pc3, pc4 = st.columns(4)
    pc1.metric(f"{tr['label']} 총지출", won(tr["total"]))
    pc2.metric("일 평균", won(tr["daily_avg"]))
    pc3.metric("건수", f"{tr['count']}건")
    if tr["change"] is None:
        pc4.metric("직전 동기간 대비", "비교 불가", help="직전 동일 기간 데이터가 없습니다.")
    else:
        pc4.metric("직전 동기간 대비", f"{tr['change']*100:+.0f}%",
                   delta=f"{won(tr['total']-tr['prev_total'])}", delta_color="inverse")

    series = tr["series"]
    fig_trend = px.line(
        series, x="period", y="amount", markers=True,
        title=f"{tr['label']} · {unit_label} 지출 추이",
    )
    fig_trend.update_traces(line_color="#4C78A8", fill="tozeroy", fillcolor="rgba(76,120,168,0.12)")
    fig_trend.update_layout(height=360, xaxis_title="", yaxis_title="원", hovermode="x unified")
    if len(series) > 1:
        avg = series["amount"].mean()
        fig_trend.add_hline(y=avg, line_dash="dash", line_color="red",
                            annotation_text=f"{unit_label} 평균 {won(avg)}",
                            annotation_position="top left")
    st.plotly_chart(fig_trend, use_container_width=True)

st.markdown("---")


# ─────────────────────────────────────────────────────────────────────────────
# 3. 자산증식 관점 핵심 메시지 (가장 위에 강조)
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("🚀 자산증식 관점 분석")

if proj["base_mode"] == "savings":
    base_label = "월 저축액 (소득−지출)"
    st.caption(
        f"투자 재원 = 월 저축액(소득 {won(proj['monthly_income'])} − 월평균지출 "
        f"{won(proj['monthly_spend'])}). 소득을 0으로 두면 '절약가능액' 기준으로 바뀝니다."
    )
else:
    base_label = "월 절약가능액(추정)"
    st.caption("투자 재원 = 지출 중 절약가능액 추정치. 사이드바에 '월 소득'을 넣으면 저축액 기준으로 계산됩니다.")

ic1, ic2, ic3 = st.columns(3)
ic1.metric(base_label, won(proj["base"]))
ic2.metric(f"월 투자액 ({save_rate*100:.0f}%)", won(proj["monthly_invest"]))
ic3.metric(
    f"{horizon}년 후 예상 자산",
    won(proj["future_value"]),
    delta=f"수익 {won(proj['gain'])}",
)

for line in az.insights(df, cfg, monthly_income):
    st.markdown(f"- {line}")

# 투자 성장 곡선
years = list(range(0, horizon + 1))
fv_curve = [az.future_value(proj["monthly_invest"], annual_return, y) for y in years]
principal_curve = [proj["monthly_invest"] * y * 12 for y in years]
growth = pd.DataFrame(
    {"연차": years * 2,
     "금액": fv_curve + principal_curve,
     "구분": ["투자 시 (복리)"] * len(years) + ["그냥 모으기 (원금)"] * len(years)}
)
fig_growth = px.area(
    growth, x="연차", y="금액", color="구분",
    title=f"절약분을 연 {annual_return*100:.0f}%로 투자했을 때의 자산 성장",
    color_discrete_map={"투자 시 (복리)": "#54A24B", "그냥 모으기 (원금)": "#BAB0AC"},
)
fig_growth.update_layout(yaxis_title="원", hovermode="x unified", height=380)
st.plotly_chart(fig_growth, use_container_width=True)

st.markdown("---")


# ─────────────────────────────────────────────────────────────────────────────
# 4. 개선 제안 — 투자 가능액 극대화 (소모성 ↓ / 성장형 ↑)
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("💡 개선 제안 · 투자 가능액 극대화")
st.caption(
    "🎯 지향점: 즉흥적 **소모성** 지출을 줄여 그 돈을 **투자·성장형 소비(교육·자기계발)**로 옮깁니다. "
    "**가치소비(가족·데이트·친구·여행)**는 삶에 중요하므로 지킵니다."
)

GROWTH_COLOR = {
    "성장형(투자·교육·자기계발)": "#54A24B",  # 초록
    "가치소비(여행·데이트·관계)": "#F2A93B",  # 주황(보호)
    "소모성(습관·즉흥)": "#E45756",          # 빨강(절감 1순위)
    "필수·생활": "#BAB0AC",                 # 회색
}

gb = az.growth_breakdown(df)
gmap = {r["gtype"]: r for r in gb.to_dict("records")}

gcol1, gcol2, gcol3, gcol4 = st.columns(4)
gcol1.metric("🌱 성장형(월)", won(gmap["growth"]["monthly"]),
             delta=f"{gmap['growth']['share']*100:.0f}%")
gcol2.metric("💖 가치소비(월)", won(gmap["value"]["monthly"]),
             delta=f"{gmap['value']['share']*100:.0f}% · 보호", delta_color="off")
gcol3.metric("💸 소모성(월)", won(gmap["wasteful"]["monthly"]),
             delta=f"{gmap['wasteful']['share']*100:.0f}% · 절감대상", delta_color="inverse")
gcol4.metric("🏠 필수·생활(월)", won(gmap["neutral"]["monthly"]),
             delta=f"{gmap['neutral']['share']*100:.0f}%", delta_color="off")

# 절감 목표 슬라이더 → 즉시 재계산 (소모성만 대상, 가치소비 제외)
cut_rate = st.slider("소모성 지출 절감 목표 (%)", 0, 100, 30,
                     help="즉흥적 소모성 지출 중 줄여서 투자로 돌릴 비율 (가치소비는 제외)") / 100
plan = az.improvement_plan(df, cfg, monthly_income, cut_rate)

rc1, rc2, rc3 = st.columns(3)
rc1.metric("월 절감액", won(plan["cut_monthly"]), delta=f"연 {won(plan['cut_yearly'])}")
rc2.metric("월 투자액 변화", won(plan["new_invest"]),
           delta=f"+{won(plan['new_invest']-plan['cur_invest'])}")
rc3.metric(f"{horizon}년 후 추가 자산", f"+{won(plan['fv_gain'])}",
           delta="소모성 절감→투자 효과")

# 좌: 성장형/가치/소모/필수 비중  /  우: 개선 전후 미래자산
ga, gb_col = st.columns(2)
with ga:
    fig_gb = px.bar(
        gb, x="monthly", y="label", orientation="h", color="label",
        title="성장형 · 가치소비 · 소모성 · 필수 (월평균)",
        text=gb["share"].map(lambda s: f"{s*100:.0f}%"),
        color_discrete_map=GROWTH_COLOR,
        category_orders={"label": [az.GROWTH_LABEL[t] for t in az.GROWTH_ORDER]},
    )
    fig_gb.update_layout(height=320, showlegend=False, xaxis_title="원", yaxis_title="")
    st.plotly_chart(fig_gb, use_container_width=True)
with gb_col:
    ba = pd.DataFrame({
        "구분": ["현재", f"개선({cut_rate*100:.0f}% 절감)"],
        "미래자산": [plan["fv_now"], plan["fv_new"]],
    })
    fig_ba = px.bar(ba, x="구분", y="미래자산", text_auto=".3s", color="구분",
                    title=f"{horizon}년 후 예상 자산: 개선 전후",
                    color_discrete_map={"현재": "#BAB0AC", f"개선({cut_rate*100:.0f}% 절감)": "#54A24B"})
    fig_ba.update_layout(height=320, showlegend=False, xaxis_title="", yaxis_title="원")
    st.plotly_chart(fig_ba, use_container_width=True)

# 실행 제안
for line in az.improvement_insights(df, plan):
    st.markdown(f"- {line}")

# 절감 후보 테이블
tgt = az.wasteful_targets(df, n=6)
ta, tb = st.columns(2)
with ta:
    st.markdown("**✂️ 소모성 절감 후보 — 카테고리**")
    if tgt["categories"].empty:
        st.caption("소모성으로 분류된 지출이 없습니다.")
    else:
        cdf = tgt["categories"].rename(
            columns={"category": "카테고리", "monthly": "월평균", "size": "건수"})
        st.dataframe(cdf[["카테고리", "월평균", "건수"]], use_container_width=True, hide_index=True,
                     column_config={"월평균": st.column_config.NumberColumn(format="%d 원")})
with tb:
    st.markdown("**🔁 자주 쓴 소모성 가맹점**")
    if tgt["merchants"].empty:
        st.caption("가맹점 데이터가 없습니다.")
    else:
        mdf = tgt["merchants"].rename(
            columns={"merchant": "가맹점", "monthly": "월평균", "size": "결제횟수"})
        st.dataframe(mdf[["가맹점", "월평균", "결제횟수"]], use_container_width=True, hide_index=True,
                     column_config={"월평균": st.column_config.NumberColumn(format="%d 원")})

st.markdown("---")


# ─────────────────────────────────────────────────────────────────────────────
# 5. 지출 가이드 비교 (월 소득 대비 권장 비율 vs 실제)
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("🎯 지출 가이드 비교")

if monthly_income <= 0:
    st.info("왼쪽 사이드바에서 '월 실수령 소득'을 입력하면 가이드 비교가 표시됩니다.")
else:
    cmp = az.budget_comparison(df, monthly_income)
    if cmp["n_months"] <= 1:
        st.caption("※ 데이터가 한 달치(또는 진행 중인 달)라, 월 목표 대비 '현재까지' 비교입니다.")

    gc1, gc2, gc3 = st.columns(3)
    gc1.metric("월 평균 총지출", won(cmp["total_spend_monthly"]),
               delta=f"소득의 {cmp['spend_ratio']*100:.0f}%")
    gc2.metric("월 저축여력", won(cmp["savings"]),
               delta=f"저축률 {cmp['savings_ratio']*100:.0f}%")
    gc3.metric("목표 저축률", f"{cmp['target_savings_ratio']*100:.1f}%",
               delta=f"{(cmp['savings_ratio']-cmp['target_savings_ratio'])*100:+.0f}%p",
               help="가이드 합계 55.3%를 제외한 권장 저축·투자 비율")

    # 목표 vs 실제 막대 (버킷별)
    rows = cmp["rows"]
    bars = pd.DataFrame(
        {"버킷": [r["bucket"] for r in rows] * 2,
         "금액": [r["target_amt"] for r in rows] + [r["actual_amt"] for r in rows],
         "구분": ["목표"] * len(rows) + ["실제"] * len(rows)}
    )
    fig_guide = px.bar(
        bars, x="버킷", y="금액", color="구분", barmode="group",
        title="가이드 목표 vs 실제 (월 기준)",
        color_discrete_map={"목표": "#BAB0AC", "실제": "#4C78A8"},
    )
    fig_guide.update_layout(height=380, xaxis_title="", yaxis_title="원")
    st.plotly_chart(fig_guide, use_container_width=True)

    # 코칭 멘트
    for line in az.guide_insights(cmp):
        st.markdown(f"- {line}")

    # 상세 표
    guide_df = pd.DataFrame([
        {"버킷": r["bucket"],
         "목표비율": f"{r['target_ratio']*100:.1f}%",
         "실제비율": f"{r['actual_ratio']*100:.1f}%",
         "목표금액": r["target_amt"],
         "실제금액": r["actual_amt"],
         "차이": r["diff"],
         "상태": "🔺 초과" if r["over"] else "🟢 이내"}
        for r in rows
    ])
    st.dataframe(
        guide_df, use_container_width=True, hide_index=True,
        column_config={
            "목표금액": st.column_config.NumberColumn(format="%d 원"),
            "실제금액": st.column_config.NumberColumn(format="%d 원"),
            "차이": st.column_config.NumberColumn(format="%d 원", help="실제-목표 (양수=초과)"),
        },
    )
    if cmp["other_amt"] > 0:
        st.caption(f"유동 지출(가이드 미포함: 대출이자·교육·의료·구독 등) 월 평균: {won(cmp['other_amt'])}")

st.markdown("---")


# ─────────────────────────────────────────────────────────────────────────────
# 6. 소비 패턴 분석
# ─────────────────────────────────────────────────────────────────────────────
st.subheader("📊 소비 패턴")

col_left, col_right = st.columns(2)

# 카테고리별 도넛
cat = az.by_category(df)
cat_disp = cat.copy()
cat_disp["비중"] = (cat_disp["share"] * 100).round(1)
with col_left:
    fig_cat = px.pie(
        cat, values="amount", names="category", hole=0.45,
        title="카테고리별 지출 비중",
    )
    fig_cat.update_traces(textposition="inside", textinfo="percent+label")
    fig_cat.update_layout(height=400, showlegend=False)
    st.plotly_chart(fig_cat, use_container_width=True)

# 필수 vs 재량
typ = az.by_type(df)
with col_right:
    fig_type = px.bar(
        typ, x="amount", y="label", orientation="h", color="type",
        title="필수 vs 재량 지출 구조", text=typ["share"].map(lambda s: f"{s*100:.0f}%"),
        color_discrete_map=TYPE_COLOR,
    )
    fig_type.update_layout(height=400, showlegend=False, xaxis_title="원", yaxis_title="")
    st.plotly_chart(fig_type, use_container_width=True)

# 월별 추이
month = az.by_month(df)
fig_month = px.bar(month, x="month", y="amount", title="월별 지출 추이", text_auto=".2s")
fig_month.update_layout(height=340, xaxis_title="", yaxis_title="원")
fig_month.add_hline(
    y=m["monthly_avg"], line_dash="dash", line_color="red",
    annotation_text=f"월 평균 {won(m['monthly_avg'])}", annotation_position="top left",
)
st.plotly_chart(fig_month, use_container_width=True)

# 카테고리 표 + 상위 가맹점
t1, t2 = st.columns(2)
with t1:
    st.markdown("**카테고리별 상세**")
    st.dataframe(
        cat_disp[["category", "amount", "count", "비중"]].rename(
            columns={"category": "카테고리", "amount": "금액", "count": "건수"}
        ),
        use_container_width=True, hide_index=True,
        column_config={"금액": st.column_config.NumberColumn(format="%d 원")},
    )
with t2:
    merch = az.top_merchants(df)
    st.markdown("**지출 상위 가맹점**")
    if merch.empty:
        st.caption("가맹점(merchant) 데이터가 없어 생략합니다.")
    else:
        st.dataframe(
            merch.rename(columns={"merchant": "가맹점", "amount": "금액", "count": "건수"}),
            use_container_width=True, hide_index=True,
            column_config={"금액": st.column_config.NumberColumn(format="%d 원")},
        )

st.markdown("---")
st.caption(
    "ℹ️ 절약가능액은 카테고리를 필수/준필수/재량으로 분류해 추정한 값이며, "
    "투자 수익률은 가정에 따른 시뮬레이션입니다. 실제 투자 손익을 보장하지 않습니다."
)
