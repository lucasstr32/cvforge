#!/usr/bin/env bash
# Smoke test after a deploy. Usage: smoke.sh <base-url> <expected-git-sha>
# Passes when /healthz reports the expected SHA and the sign-in page loads. It retries, because
# an app scaled to zero needs a few seconds to wake up. It sends no credentials.
set -euo pipefail

base="${1:?usage: smoke.sh <base-url> <expected-git-sha>}"
sha="${2:?usage: smoke.sh <base-url> <expected-git-sha>}"
attempts="${SMOKE_ATTEMPTS:-30}"
delay="${SMOKE_DELAY:-10}"

check() {
  local body code
  body="$(curl -fsS --max-time 10 "$base/healthz" 2>/dev/null || true)"
  [[ "$body" == *"\"sha\":\"$sha\""* ]] || return 1
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 10 "$base/signin" 2>/dev/null || true)"
  [[ "$code" == "200" ]]
}

for ((i = 1; i <= attempts; i++)); do
  if check; then
    echo "Smoke test passed."
    exit 0
  fi
  echo "Not ready yet (attempt $i of $attempts)."
  sleep "$delay"
done

echo "Smoke test failed: /healthz did not show the expected SHA, or the sign-in page did not load." >&2
exit 1
