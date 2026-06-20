"""환경 변수 로딩 · 앱 설정 중앙 관리.

`.env` 파일을 읽어 환경 변수로 주입하고, 타입 변환된 설정값을 한곳에서 제공한다.
이 모듈을 import 하는 시점에 자동으로 load_dotenv() 가 호출되므로,
다른 모듈은 `from config import DB_PATH` 처럼 값만 가져다 쓰면 된다.

우선순위: 실제 OS 환경 변수 > .env 파일 > 아래 기본값
(load_dotenv 는 이미 설정된 OS 환경 변수를 덮어쓰지 않는다)
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# 프로젝트 루트의 .env 를 로드 (파일이 없어도 조용히 통과)
load_dotenv(BASE_DIR / ".env")

# ─────────────────────────────────────────────────────────────────────────────
# 설정값
# ─────────────────────────────────────────────────────────────────────────────
APP_ENV = os.getenv("APP_ENV", "development")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
IS_PRODUCTION = APP_ENV == "production"

# DB 경로: 상대경로면 프로젝트 루트 기준으로 해석
_db_raw = os.getenv("DB_PATH", "spending.db")
DB_PATH = Path(_db_raw) if Path(_db_raw).is_absolute() else BASE_DIR / _db_raw
