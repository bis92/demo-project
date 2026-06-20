"""테스트 공용 픽스처.

작은 in-memory 거래 DataFrame을 만들어 analyzer 의 순수 함수를 검증한다.
파일·DB·Streamlit 없이 메모리상에서만 동작한다.

raw 입력을 analyzer.validate_and_clean 으로 통과시켜, 실제 앱과 동일하게
type/month/weekday 파생 컬럼이 붙은 '정제 완료' DataFrame을 돌려준다.
"""

from __future__ import annotations

import pandas as pd
import pytest

import analyzer as az


def _build(rows: list[dict]) -> pd.DataFrame:
    """rows(거래 dict 목록)를 정제된 분석용 DataFrame으로 변환한다.

    각 dict는 최소 date/amount/category 를 가진다 (merchant 등 선택).
    """
    return az.validate_and_clean(pd.DataFrame(rows))


@pytest.fixture
def make_df():
    """rows -> 정제된 DataFrame 빌더를 반환하는 팩토리 픽스처."""
    return _build


@pytest.fixture
def one_month_df():
    """한 달(2026-06) 안의 거래 3건. 월 환산이 1:1이라 손계산 검증에 쓰기 좋다.

      - 월세  100,000원  → essential
      - 식비   60,000원  → semi
      - 외식   40,000원  → discretionary (습관성 카테고리이기도 함)
    총 200,000원 / n_months=1.
    """
    return _build([
        {"date": "2026-06-05", "amount": 100000, "category": "월세", "merchant": "행복빌라"},
        {"date": "2026-06-10", "amount": 60000, "category": "식비", "merchant": "동네마트"},
        {"date": "2026-06-20", "amount": 40000, "category": "외식", "merchant": "고깃집"},
    ])


@pytest.fixture
def three_month_df():
    """3개월(4·5·6월)에 걸친 거래. window_slice / trend_summary 검증용.

      - 2026-04-10  30,000원  외식
      - 2026-05-10  30,000원  외식
      - 2026-06-10  50,000원  외식
    """
    return _build([
        {"date": "2026-04-10", "amount": 30000, "category": "외식"},
        {"date": "2026-05-10", "amount": 30000, "category": "외식"},
        {"date": "2026-06-10", "amount": 50000, "category": "외식"},
    ])
