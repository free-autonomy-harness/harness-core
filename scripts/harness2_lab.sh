#!/usr/bin/env bash
# P3.4: воспроизводимый Harness² JobBench lab (offline, НЕ миграция harness).
# Требования: bash, git, python3.12, node/npm. Секреты только через env.
#
# DURABLE LAB (контракт хранения данных):
#   Все данные лаборатории (клон upstream, .venv, dependencies/, runs/jb/**)
#   живут в каталоге `.harness-state/harness2-lab` внутри репозитория —
#   НЕ в /tmp: /tmp эфемерный, между прогонами клон/venv/артефакты теряются.
#   Переопределение каталога: HARNESS2_LAB_DIR=<путь> — абсолютный либо
#   относительный к корню репозитория (`~` разворачивается).
#   Путь приводится к абсолютному ДО `cd "$LAB_DIR"`: иначе относительный путь
#   после cd разрешился бы от корня lab (вложенный .harness-state/.../runs/jb),
#   и машинный отчёт писался бы не туда (артефакты CI его бы не нашли).
#   В GitHub Actions runner эфемерный: workflow сохраняет lab через
#   actions/cache (.harness-state/harness2-lab) и выгружает runs/jb как
#   artifact (actions/upload-artifact) — это персистентность в CI.
#   Каталог lab игнорируется git (.gitignore: .harness-state/).
#
# Режимы:
#   setup — checkout/venv/uv + JobBench setup (кэш dependencies)
#   check — harness2-check (конфигурация без модельных вызовов)
#   path  — показать разрешённые durable-пути (без сети и клонов)
#   run   — k=1, один домен/одна задача + judge + report (нужен NVIDIA_API_KEY);
#           после прогона пишет runs/jb/harness2-report.json (status/score/wall_s/...)
#           и НЕ проходит молча: rc!=0 при status != success
set -euo pipefail

MODE="${1:-check}"
DOMAIN="${HARNESS2_DOMAIN:-bookkeeping_accounting_and_auditing_clerks}"
MAX_TASKS="${HARNESS2_MAX_TASKS:-1}"
LAB_DIR="${HARNESS2_LAB_DIR:-.harness-state/harness2-lab}"
COMMIT="6868817518876de8fd170c6a8354daca273b6191"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --- durable path resolution (до любого cd) ------------------------------
case "$LAB_DIR" in
  "~") LAB_DIR="$HOME" ;;
  "~/"*) LAB_DIR="$HOME/${LAB_DIR#\~/}" ;;
esac
case "$LAB_DIR" in
  /*) ;;
  *) LAB_DIR="$REPO_ROOT/$LAB_DIR" ;;
esac
RUNS_DIR="$LAB_DIR/runs/jb"

if [ "$MODE" = "path" ]; then
  echo "LAB_DIR=$LAB_DIR"
  echo "RUNS_DIR=$RUNS_DIR"
  exit 0
fi

mkdir -p "$(dirname "$LAB_DIR")"
if [ -d "$LAB_DIR" ] && [ ! -d "$LAB_DIR/.git" ] && [ -n "$(ls -A "$LAB_DIR" 2>/dev/null)" ]; then
  echo "harness2-lab: $LAB_DIR уже существует и не является клоном git — удалите каталог или задайте HARNESS2_LAB_DIR" >&2
  exit 4
fi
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
  echo "unknown mode: $MODE (expected setup|check|path|run)" >&2
  exit 2
fi
if [ -z "${NVIDIA_API_KEY:-}" ]; then
  echo "NVIDIA_API_KEY is required for run" >&2
  exit 3
fi

# run: не падаем молча на judge/report — машинный отчёт нужен и при провале.
# Пути — абсолютные (RUNS_DIR), поэтому лежат в durable lab, а не в /tmp
# и не во вложенном lab/.harness-state/... (относительный путь после cd).
mkdir -p "$RUNS_DIR"
set +e
harness2 --bench jb --k 1 --mode parallel \
  --only-domains "$DOMAIN" --max-tasks "$MAX_TASKS"
run_rc=$?
harness2-judge --bench jb --k 1 --mode parallel 2>&1 | tee "$RUNS_DIR/judge.log"
judge_rc=${PIPESTATUS[0]}
# judge.log уходит в артефакты — маскируем значения секретов на диске.
python3 "$REPO_ROOT/scripts/harness2_report.py" --redact-file "$RUNS_DIR/judge.log"
harness2-report --bench jb --k 1 --mode parallel > "$RUNS_DIR/report.txt" 2>&1
report_rc=$?
set -e

python3 "$REPO_ROOT/scripts/harness2_report.py" \
  --root "$RUNS_DIR" \
  --out "$RUNS_DIR/harness2-report.json"
cat "$RUNS_DIR/harness2-report.json"
status="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$RUNS_DIR/harness2-report.json")"
if [ "$status" != "success" ]; then
  echo "harness2-lab: status=$status (run_rc=$run_rc judge_rc=$judge_rc report_rc=$report_rc)" >&2
  exit 1
fi
