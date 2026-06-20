#!/bin/bash
# 앱 실행 한 방: 문법 컴파일 점검 → 기존 프로세스 정리 → headless 기동 →
# 준비 상태 폴링 → 접속 URL과 로그 경로 출력.
#
# 세션마다 손으로 반복하던 (py_compile → pkill → streamlit run → curl 폴링) 루프를 대체한다.
#
# 사용법:
#   bash scripts/run_app.sh            # 포그라운드 기동 전 점검만 하고 헤드리스 실행
#   PORT=8533 bash scripts/run_app.sh  # 포트 지정
#   STOP=1 bash scripts/run_app.sh     # 실행 중인 앱만 정리하고 종료

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="./.venv/bin/python"
ST="./.venv/bin/streamlit"
PORT="${PORT:-8501}"
LOG="/tmp/streamlit_app_${PORT}.log"

stop_existing() {
  pkill -f "streamlit run app.py" 2>/dev/null && echo "기존 streamlit 종료" || true
  sleep 1
}

if [ "${STOP:-0}" = "1" ]; then
  stop_existing
  echo "정리 완료."
  exit 0
fi

if [ ! -x "$PY" ]; then
  echo "✗ .venv 가 없습니다. 먼저: python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

echo "=== 1) 문법 컴파일 점검 ==="
"$PY" -m py_compile app.py analyzer.py db.py config.py && echo "✓ compile OK"

echo "=== 2) 기존 프로세스 정리 ==="
stop_existing

echo "=== 3) headless 기동 (port $PORT) ==="
"$ST" run app.py --server.headless true --server.port "$PORT" >"$LOG" 2>&1 &
APP_PID=$!

echo "=== 4) 준비 상태 폴링 ==="
ready=0
for _ in $(seq 1 15); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$PORT/" 2>/dev/null || echo 000)"
  if [ "$code" = "200" ]; then ready=1; break; fi
  # 프로세스가 죽었으면 즉시 로그 보여주고 중단
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    echo "✗ 기동 실패 — 로그:"; tail -20 "$LOG"; exit 1
  fi
  sleep 1
done

if [ "$ready" = "1" ]; then
  echo "✓ 준비 완료"
  echo "  URL : http://localhost:$PORT/"
  echo "  PID : $APP_PID  (종료: STOP=1 bash scripts/run_app.sh)"
  echo "  LOG : $LOG"
else
  echo "✗ 15초 내 200 응답 없음 — 로그:"; tail -20 "$LOG"; exit 1
fi
