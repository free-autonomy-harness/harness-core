#!/usr/bin/env bash
# P3.4: воспроизводимый Harness² JobBench lab (offline, НЕ миграция harness).
# Требования: bash, git, python3.12, node/npm. Секреты только через env.
# Режимы:
#   setup — checkout/venv/uv + JobBench setup (кэш dependencies)
#   check — harness2-check (конфигурация без модельных вызовов)
#   run   — k=1, один домен/одна задача + judge + report (нужен NVIDIA_API_KEY)
set -euo pipefail

MODE="${1:-check}"
DOMAIN="${HARNESS2_DOMAIN:-bookkeeping_accounting_and_auditing_clerks}"
MAX_TASKS="${HARNESS2_MAX_TASKS:-1}"
LAB_DIR="${HARNESS2_LAB_DIR:-.harness-state/harness2-lab}"
COMMIT="6868817518876de8fd170c6a8354daca273b6191"

mkdir -p "$(dirname "$LAB_DIR")"
if [ ! -d "$LAB_DIR/.git" ]; then
  git clone --filter=blob:none https://github.com/google-research/harness2 "$LAB_DIR"
fi
git -C "$LAB_DIR" fetch --depth 1 origin "$COMMIT"
git -C "$LAB_DIR" checkout --detach "$COMMIT"
cd "$LAB_DIR"

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
python -m pip install --quiet --upgrade pip uv
python -m pip install --quiet -e '.[render]'

# setup идемпотентен и кэшируется в dependencies/ — не качаем всё заново.
harness2-setup jb

if [ "$MODE" = "setup" ]; then
  echo "setup complete: $LAB_DIR"
  exit 0
fi

: "${HARNESS2_SOLVER_MODEL:=nvidia/z-ai/glm-5.3-flash}"
: "${HARNESS2_IMPROVER_MODEL:=$HARNESS2_SOLVER_MODEL}"
: "${HARNESS2_JUDGE_BASE_URL:=https://integrate.api.nvidia.com/v1}"
: "${HARNESS2_JUDGE_MODEL:=z-ai/glm-5.3-flash}"
: "${HARNESS2_JUDGE_API_KEY:=${NVIDIA_API_KEY:-}}"
export HARNESS2_SOLVER_MODEL HARNESS2_IMPROVER_MODEL
export HARNESS2_JUDGE_BASE_URL HARNESS2_JUDGE_MODEL HARNESS2_JUDGE_API_KEY

harness2-check --bench jb

if [ "$MODE" = "check" ]; then
  echo "check complete (без модельных вызовов)"
  exit 0
fi
if [ "$MODE" != "run" ]; then
  echo "unknown mode: $MODE (expected setup|check|run)" >&2
  exit 2
fi
if [ -z "${NVIDIA_API_KEY:-}" ]; then
  echo "NVIDIA_API_KEY is required for run" >&2
  exit 3
fi

harness2 --bench jb --k 1 --mode parallel \
  --only-domains "$DOMAIN" --max-tasks "$MAX_TASKS"
harness2-judge --bench jb --k 1 --mode parallel
harness2-report --bench jb --k 1 --mode parallel
