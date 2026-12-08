#!/usr/bin/env bash
# Checks smoke.sh against a tiny local server: it must pass for the right SHA and fail otherwise.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
site="$(mktemp -d)"
trap 'kill "$server_pid" 2>/dev/null || true; rm -rf "$site"' EXIT

printf '{"status":"ok","sha":"abc1234"}' > "$site/healthz"
printf 'sign in' > "$site/signin"
port=18765
(cd "$site" && python3 -m http.server "$port" --bind 127.0.0.1 >/dev/null 2>&1) &
server_pid=$!
sleep 1

export SMOKE_ATTEMPTS=2 SMOKE_DELAY=0

bash "$here/smoke.sh" "http://127.0.0.1:$port" abc1234
echo "ok: right SHA passes"

if bash "$here/smoke.sh" "http://127.0.0.1:$port" other999 >/dev/null 2>&1; then
  echo "FAIL: a wrong SHA passed" >&2
  exit 1
fi
echo "ok: wrong SHA fails"

rm "$site/signin"
if bash "$here/smoke.sh" "http://127.0.0.1:$port" abc1234 >/dev/null 2>&1; then
  echo "FAIL: a missing sign-in page passed" >&2
  exit 1
fi
echo "ok: missing sign-in page fails"
