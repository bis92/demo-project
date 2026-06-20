"""분석용 샘플 CSV 생성기.

표준 컬럼(날짜, 금액, 카테고리, 가맹점, 결제수단)에 맞춘 6개월치 가상
소비 내역을 만들어 sample_data.csv 로 저장한다.

    python generate_sample.py
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta

random.seed(42)  # 재현 가능하도록 고정

# 카테고리별 (가맹점 후보, 1회 지출 금액 범위, 월 평균 발생 횟수)
SPEC = {
    "주거/통신": (["KT통신요금", "월세이체", "관리비"], (50_000, 600_000), 3),
    "의료": (["서울내과", "튼튼치과", "온누리약국"], (8_000, 90_000), 1),
    "교통": (["지하철", "버스", "카카오T", "GS칼텍스"], (1_250, 60_000), 18),
    "식비": (["이마트", "홈플러스", "동네반찬가게", "쿠팡 로켓프레시"], (12_000, 95_000), 8),
    "카페/간식": (["스타벅스", "투썸플레이스", "이디야", "메가커피"], (2_000, 9_000), 22),
    "외식": (["김밥천국", "백종원의가게", "스시오마카세", "BBQ"], (9_000, 85_000), 7),
    "배달": (["배달의민족", "쿠팡이츠", "요기요"], (13_000, 42_000), 9),
    "쇼핑": (["무신사", "쿠팡", "올리브영", "다이소"], (8_000, 180_000), 6),
    "문화/여가": (["CGV", "교보문고", "넷플릭스결제", "PC방"], (5_000, 55_000), 4),
    "구독": (["유튜브프리미엄", "Spotify", "ChatGPT Plus", "쿠팡와우"], (4_900, 29_000), 4),
    "술/유흥": (["포차이야기", "와인바", "호프집"], (18_000, 90_000), 3),
}

PAYMENTS = ["신한카드", "국민카드", "토스", "현금"]

START = date(2025, 12, 1)
MONTHS = 6


def month_range(start: date, months: int):
    """start 부터 months 개월간 각 달의 (시작일, 일수)."""
    y, m = start.year, start.month
    for _ in range(months):
        if m == 12:
            nxt = date(y + 1, 1, 1)
        else:
            nxt = date(y, m + 1, 1)
        first = date(y, m, 1)
        days = (nxt - first).days
        yield first, days
        y, m = nxt.year, nxt.month


def main() -> None:
    rows = []
    for first, days in month_range(START, MONTHS):
        for category, (merchants, (lo, hi), freq) in SPEC.items():
            # 월별로 ±30% 변동을 줘 현실감 부여
            count = max(0, int(round(freq * random.uniform(0.7, 1.3))))
            for _ in range(count):
                day = first + timedelta(days=random.randint(0, days - 1))
                amount = random.randint(lo, hi)
                # 1000원 단위로 살짝 정리
                amount = int(round(amount / 100) * 100)
                rows.append(
                    {
                        "날짜": day.isoformat(),
                        "금액": amount,
                        "카테고리": category,
                        "가맹점": random.choice(merchants),
                        "결제수단": random.choice(PAYMENTS),
                    }
                )

    rows.sort(key=lambda r: r["날짜"])

    with open("sample_data.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f, fieldnames=["날짜", "금액", "카테고리", "가맹점", "결제수단"]
        )
        writer.writeheader()
        writer.writerows(rows)

    total = sum(r["금액"] for r in rows)
    print(f"sample_data.csv 생성 완료: {len(rows)}건, 총 {total:,}원")


if __name__ == "__main__":
    main()
