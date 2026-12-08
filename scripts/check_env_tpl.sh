#!/usr/bin/env bash
# Checks that the env template (.env.tpl) holds variable names only, never values.
# Real values live in the git-ignored .env. Only the non-secret settings listed in
# allowed_values may have a value in the template. Values are never printed.
#
# Usage: check_env_tpl.sh [file]
#   With no argument it reads the staged .env.tpl from git (not the working file).
set -u
allowed_values=" LLM_MODE LLM_TPM_BUDGET LLM_CASSETTE_DIR "

if [ $# -gt 0 ]; then
  content=$(cat -- "$1") || exit 1
else
  cd "$(git rev-parse --show-toplevel)" || exit 1
  content=$(git show :.env.tpl 2>/dev/null) || {
    echo "FAIL .env.tpl is not tracked or staged"
    exit 1
  }
fi

fail=0
line_no=0
while IFS= read -r line; do
  line_no=$((line_no + 1))
  case "$line" in '' | '#'*) continue ;; esac
  if [[ "$line" != *=* ]]; then
    echo "FAIL line $line_no: expected NAME="
    fail=1
    continue
  fi
  name=${line%%=*}
  value=${line#*=}
  if [ -n "$value" ] && [[ "$allowed_values" != *" $name "* ]]; then
    echo "FAIL line $line_no: $name has a value (put values in .env, not .env.tpl)"
    fail=1
  fi
done <<<"$content"

[ "$fail" -eq 0 ] && echo "ok   .env.tpl holds names only"
exit "$fail"
