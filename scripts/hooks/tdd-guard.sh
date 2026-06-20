#!/bin/bash
# TDD Guard Hook — PreToolUse[Edit|Write]
# 구현 코드(.py)를 작성하려 할 때, 해당 모듈의 테스트 파일이 먼저 존재하는지 체크.
# 테스트 없이 새 구현 코드를 작성하려 하면 차단한다.
#
# 원본(TS/Next.js): https://github.com/jha0313/finsight/blob/main/scripts/hooks/tdd-guard.sh
# 이 버전은 Python(pytest 규칙: test_*.py / *_test.py / tests/)에 맞게 변환한 것이다.

INPUT=$(cat)

# stdin JSON에서 대상 파일 경로 추출 (jq 불필요 — python3로 파싱)
FILE_PATH=$(printf '%s' "$INPUT" | python3 -c \
  "import sys,json; print(json.load(sys.stdin).get('tool_input',{}).get('file_path',''))" \
  2>/dev/null)

# 파일 경로가 없으면 통과
if [ -z "$FILE_PATH" ]; then
  exit 0
fi

ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)

# 프로젝트가 아직 스캐폴딩되지 않았으면(의존성 선언 없음) TDD 가드를 건너뛴다.
# requirements.txt / pyproject.toml 중 하나라도 생기면 이후 소스 편집에 TDD가 적용된다.
if [ ! -f "$ROOT/requirements.txt" ] && [ ! -f "$ROOT/pyproject.toml" ]; then
  exit 0
fi

# 테스트 파일 자체를 만들거나 수정하는 건 허용
case "$FILE_PATH" in
  *test_*|*_test.*|*test*|*spec*|*__tests__*|*/tests/*)
    exit 0
    ;;
esac

# .claude/ 인프라(설정·훅·문서)와 scripts/·workflows/ 오케스트레이션은 TDD 비대상 — 허용.
case "$FILE_PATH" in
  */.claude/*|*/scripts/*|*/workflows/*)
    exit 0
    ;;
esac

# 설정/문서/데이터 파일은 테스트 불필요 — 허용
case "$FILE_PATH" in
  *.json|*.toml|*.cfg|*.ini|*.txt|*.md|*.css|*.scss|*.yml|*.yaml|*.env*|*.csv|*.xlsx|*.db|.gitignore)
    exit 0
    ;;
esac

# 기존 레거시 모듈은 아직 테스트가 없으므로 허용 (신규 로직에만 TDD 강제).
# 이 목록에 없는 '새 .py 모듈'을 만들 때부터 테스트가 요구된다.
case "$(basename "$FILE_PATH")" in
  app.py|analyzer.py|db.py|config.py|generate_sample.py)
    exit 0
    ;;
esac

# Python 소스(.py)면 테스트 파일 존재 여부 확인
case "$FILE_PATH" in
  *.py)
    DIR=$(dirname "$FILE_PATH")
    BASENAME=$(basename "$FILE_PATH" .py)
    TEST_FOUND=false

    # 1) 같은 폴더의 test_<name>.py / <name>_test.py
    for CAND in \
      "${DIR}/test_${BASENAME}.py" \
      "${DIR}/${BASENAME}_test.py" \
      "${DIR}/tests/test_${BASENAME}.py" \
      "${DIR}/tests/${BASENAME}_test.py" \
      "${DIR}/__tests__/test_${BASENAME}.py" \
      "${ROOT}/tests/test_${BASENAME}.py" \
      "${ROOT}/tests/${BASENAME}_test.py"; do
      if [ -f "$CAND" ]; then
        TEST_FOUND=true
        break
      fi
    done

    if [ "$TEST_FOUND" = false ]; then
      cat << EOF
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "TDD GUARD: '${BASENAME}'에 대한 테스트 파일이 없습니다. 구현 코드를 작성하기 전에 테스트를 먼저 작성하세요. (예: tests/test_${BASENAME}.py 또는 ${DIR}/test_${BASENAME}.py)"
  }
}
EOF
    fi
    ;;
esac

exit 0
