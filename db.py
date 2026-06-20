"""SQLite 기반 데이터 관리 — 거래내역 누적 저장 · 업로드 이력 · 설정값.

Streamlit/분석 로직과 분리된 순수 저장 계층. `spending.db` 파일 하나에
모든 데이터를 담는다. 외부 서버·계정·키가 필요 없다.

테이블
- uploads      : 업로드 1회를 1행으로 기록 (이력 관리)
- transactions : 정제된 거래 1건을 1행으로 누적 저장 (upload_id로 묶음)
- settings     : 월 실수령 소득 등 사용자 설정값 (key-value)

거래내역의 파생 컬럼(type/month/weekday)은 저장하지 않고, 불러올 때
analyzer 규칙으로 다시 계산한다. (분류 기준이 바뀌어도 일관성 유지)
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pandas as pd

import analyzer as az
from config import DB_PATH  # .env 기반 경로 (기본값: 프로젝트 루트의 spending.db)

# DB에 저장하는 거래 핵심 컬럼 (파생 컬럼 type/month/weekday 제외)
_CORE_COLS = ["date", "amount", "category", "merchant", "payment", "memo"]


# ─────────────────────────────────────────────────────────────────────────────
# 연결 / 스키마
# ─────────────────────────────────────────────────────────────────────────────
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """테이블이 없으면 생성한다. 매 실행 시 호출해도 안전하다."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS uploads (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                source_name  TEXT    NOT NULL,
                uploaded_at  TEXT    NOT NULL,
                n_rows       INTEGER NOT NULL,
                period_start TEXT,
                period_end   TEXT,
                total_amount REAL
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                upload_id INTEGER NOT NULL REFERENCES uploads(id) ON DELETE CASCADE,
                date      TEXT    NOT NULL,
                amount    REAL    NOT NULL,
                category  TEXT    NOT NULL,
                merchant  TEXT,
                payment   TEXT,
                memo      TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_tx_upload ON transactions(upload_id);

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )


# ─────────────────────────────────────────────────────────────────────────────
# 거래내역 저장 / 조회 / 삭제
# ─────────────────────────────────────────────────────────────────────────────
def save_dataframe(df: pd.DataFrame, source_name: str) -> int:
    """정제된 거래 DataFrame을 새 업로드로 저장하고 upload_id를 반환한다.

    df는 validate_and_clean / read_excel 결과(컬럼: date, amount, category,
    merchant, payment, memo …)를 기대한다.
    """
    if df is None or df.empty:
        raise ValueError("저장할 거래 데이터가 없습니다.")

    rows = df.copy()
    for col in _CORE_COLS:
        if col not in rows.columns:
            rows[col] = ""
    rows["date"] = pd.to_datetime(rows["date"]).dt.strftime("%Y-%m-%d")

    period_start = rows["date"].min()
    period_end = rows["date"].max()
    total_amount = float(pd.to_numeric(rows["amount"]).sum())
    uploaded_at = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO uploads "
            "(source_name, uploaded_at, n_rows, period_start, period_end, total_amount) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (source_name, uploaded_at, len(rows), period_start, period_end, total_amount),
        )
        upload_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO transactions "
            "(upload_id, date, amount, category, merchant, payment, memo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    upload_id,
                    r["date"],
                    float(r["amount"]),
                    str(r["category"]),
                    str(r["merchant"]),
                    str(r["payment"]),
                    str(r["memo"]),
                )
                for _, r in rows.iterrows()
            ],
        )
    return int(upload_id)


def list_uploads() -> pd.DataFrame:
    """업로드 이력을 최신순으로 반환한다 (없으면 빈 DataFrame)."""
    with get_conn() as conn:
        return pd.read_sql_query(
            "SELECT id, source_name, uploaded_at, n_rows, "
            "period_start, period_end, total_amount "
            "FROM uploads ORDER BY id DESC",
            conn,
        )


def load_transactions(upload_ids: list[int] | None = None) -> pd.DataFrame:
    """저장된 거래를 불러와 분석 가능한 DataFrame으로 복원한다.

    upload_ids가 None이면 전체, 리스트면 해당 업로드만 합쳐서 반환한다.
    파생 컬럼(type/month/weekday)은 analyzer 규칙으로 다시 계산한다.
    """
    query = (
        "SELECT date, amount, category, merchant, payment, memo FROM transactions"
    )
    params: tuple = ()
    if upload_ids is not None:
        if not upload_ids:
            return pd.DataFrame(columns=_CORE_COLS)
        placeholders = ",".join("?" for _ in upload_ids)
        query += f" WHERE upload_id IN ({placeholders})"
        params = tuple(int(i) for i in upload_ids)
    query += " ORDER BY date"

    with get_conn() as conn:
        df = pd.read_sql_query(query, conn, params=params)

    if df.empty:
        return df

    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = pd.to_numeric(df["amount"])
    df["category"] = df["category"].astype(str)
    for opt in ("merchant", "payment", "memo"):
        df[opt] = df[opt].fillna("").astype(str)

    # 파생 컬럼 재계산 (analyzer.validate_and_clean과 동일 규칙)
    df["type"] = df["category"].map(az.CATEGORY_TYPE).fillna("discretionary")
    df["month"] = df["date"].dt.to_period("M").astype(str)
    df["weekday"] = df["date"].dt.dayofweek
    return df.reset_index(drop=True)


def delete_upload(upload_id: int) -> None:
    """업로드 1건과 그에 속한 거래를 모두 삭제한다 (CASCADE)."""
    with get_conn() as conn:
        conn.execute("DELETE FROM uploads WHERE id = ?", (int(upload_id),))


def clear_all_transactions() -> None:
    """모든 업로드·거래를 비운다 (설정값은 유지)."""
    with get_conn() as conn:
        conn.execute("DELETE FROM transactions")
        conn.execute("DELETE FROM uploads")


# ─────────────────────────────────────────────────────────────────────────────
# 설정값 (월 실수령 소득 등)
# ─────────────────────────────────────────────────────────────────────────────
def set_setting(key: str, value) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


def get_setting(key: str, default: str | None = None) -> str | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
    return row[0] if row else default


def get_monthly_income(default: int = 3_000_000) -> int:
    """저장된 월 실수령 소득을 반환한다 (없으면 default)."""
    val = get_setting("monthly_income")
    try:
        return int(float(val)) if val is not None else default
    except (ValueError, TypeError):
        return default


def set_monthly_income(value: int) -> None:
    set_setting("monthly_income", int(value))
