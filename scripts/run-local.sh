#!/usr/bin/env bash
# Runs the whole app on this machine: the database, the migrations, the api, the worker and
# the web app. It reads the git-ignored .env at the repo root (the variable names are in
# .env.tpl). A variable already set in your shell wins over the file.
#
#   scripts/run-local.sh        the app on the `reports` database, until Ctrl-C. Email and
#                               password sign-in; emails go to a local outbox folder
#   scripts/run-local.sh e2e    the browser test on the `reports_test` database: dev sign-in,
#                               recorded model answers, a temporary blob folder
#
# It changes the database (migrations) and starts docker, so you run it, not the assistant.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

mode="${1:-app}"
[[ "$mode" == app || "$mode" == e2e ]] || { echo "usage: $0 [e2e]" >&2; exit 2; }

# Reads KEY=VALUE lines as text. The file is never run as shell code, so a value may hold $, a
# space or a quote. Matching surrounding quotes are removed. A variable already set wins.
load_env() {
  local line key value
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    key="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then value="${BASH_REMATCH[1]}"; fi
    [[ -n "${!key:-}" ]] || export "$key=$value"
  done <"$1"
}

# Prints the names of the missing variables, never a value.
need() {
  local missing=()
  for name in "$@"; do [[ -n "${!name:-}" ]] || missing+=("$name"); done
  [[ ${#missing[@]} -eq 0 ]] || { echo "not set (add to .env): ${missing[*]}" >&2; exit 1; }
}

if [[ -f .env ]]; then load_env .env; fi

pids=()
logs="$(mktemp -d)"
blobs_to_remove=""
cleanup() {
  # Each service has its own process group, so its child processes stop with it.
  for pid in "${pids[@]:-}"; do [[ -n "$pid" ]] && kill -- "-$pid" 2>/dev/null || true; done
  [[ -n "$blobs_to_remove" ]] && rm -rf "$blobs_to_remove"
  echo "Logs of this run: $logs"
}
trap cleanup EXIT

wait_for() { # url, name
  for _ in $(seq 1 60); do
    curl -fs -o /dev/null "$1" && return 0
    sleep 2
  done
  echo "$2 did not start; see $logs" >&2
  return 1
}

start() { # name, command...
  local name="$1"; shift
  setsid "$@" >"$logs/$name.log" 2>&1 &
  pids+=("$!")
}

need DB_ADMIN_PASSWORD DB_PASSWORD DB_MIGRATIONS_PASSWORD AUTH_SECRET

export API_URL="http://127.0.0.1:8000"
export STORAGE_BACKEND=local
export PORT=3000

if [[ "$mode" == e2e ]]; then
  need TEST_DATABASE_URL TEST_DATABASE_MIGRATIONS_URL AUTH_DEV_SECRET
  # The migrations and the test truncate tables: only a database ending in _test.
  for url in "$TEST_DATABASE_URL" "$TEST_DATABASE_MIGRATIONS_URL"; do
    name="${url%%\?*}"
    [[ "${name##*/}" == *_test ]] || { echo "the e2e run needs a database ending in _test" >&2; exit 1; }
  done
  export DATABASE_URL="$TEST_DATABASE_URL" DATABASE_MIGRATIONS_URL="$TEST_DATABASE_MIGRATIONS_URL"
  export ENV=test AUTH_MODE=dev AUTH_URL="http://localhost:3000" LLM_MODE=replay
  # The answers were recorded with the default limits. A larger budget from .env changes which
  # calls the template analysis makes (it adds a review), and those were never recorded.
  export LLM_TPM_BUDGET=8000 LLM_MAX_OUTPUT_TOKENS="" TEMPLATE_ANALYSIS_MAX_CALLS=""
  # Absolute: the worker starts in apps/api, where the default relative folder does not exist.
  export LLM_CASSETTE_DIR="$PWD/fixtures/synthetic/cassettes"
  blobs_to_remove="$(mktemp -d)"
  export BLOB_LOCAL_DIR="$blobs_to_remove"
  export E2E_WEB_URL="http://localhost:3000" E2E_BLOB_DIR="$BLOB_LOCAL_DIR"
  export E2E_ARTIFACTS_DIR="$logs"  # a failing browser test saves its pages beside the logs
else
  need DATABASE_URL DATABASE_MIGRATIONS_URL AUTH_TOKEN_SECRET AUTH_BOOTSTRAP_CODE
  # Password sign-in with emails written to files, never sent. Your .env may override these.
  export ENV="${ENV:-local}" AUTH_MODE="${AUTH_MODE:-password}" AUTH_URL="${AUTH_URL:-http://localhost:3000}"
  export EMAIL_MODE="${EMAIL_MODE:-outbox}" EMAIL_FROM="${EMAIL_FROM:-reports@example.test}"
  export APP_BASE_URL="${APP_BASE_URL:-http://localhost:3000}"
  export EMAIL_OUTBOX_DIR="${EMAIL_OUTBOX_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/cvforge/outbox}"
  # Used only when LLM_MODE=replay. Absolute, for the same reason as in the e2e branch.
  export LLM_CASSETTE_DIR="${LLM_CASSETTE_DIR:-$PWD/fixtures/synthetic/cassettes}"
  export BLOB_LOCAL_DIR="${BLOB_LOCAL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/cvforge/blobs}"
  mkdir -p "$BLOB_LOCAL_DIR"
fi

# The web app runs as a production build, like the deployed one: `next dev` fails on the session
# bar and reloads the page forever.
npm run build --workspace apps/web
docker compose up -d --wait db
(cd apps/api && uv run alembic upgrade head)

start api bash -c 'cd apps/api && exec uv run uvicorn --factory reports_app.main:create_app_from_env --host 127.0.0.1 --port 8000 --no-access-log'
start worker bash -c 'cd apps/api && exec uv run python -m reports_app.jobs'
start web npm run start --workspace apps/web

wait_for "$API_URL/healthz" "the api"
wait_for "http://localhost:3000/healthz" "the web app"

if [[ "$mode" == e2e ]]; then
  npm run test:e2e
else
  echo "Running: web http://localhost:3000, api $API_URL. Ctrl-C stops everything."
  echo "Emails (setup, invitation and reset links) are written to: $EMAIL_OUTBOX_DIR"
  echo "Numbered 0001-..., 0002-...: the highest is the newest, and latest.eml is always a copy of it."
  wait
fi
