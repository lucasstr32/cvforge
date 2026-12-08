#!/usr/bin/env bash
# Verifies .gitignore keeps personal data and secrets out of git while still
# allowing synthetic fixtures, documentation and source folders.
# Exit 1 on any mismatch or error.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
fail=0

# git check-ignore exits 0 = ignored, 1 = not ignored, anything else = error.
expect_ignored() {
  git check-ignore -q --no-index -- "$1"
  rc=$?
  if [ "$rc" -eq 0 ]; then echo "ok   ignored      $1"
  else echo "FAIL not ignored  $1 (exit $rc)"; fail=1; fi
}
expect_tracked() {
  git check-ignore -q --no-index -- "$1"
  rc=$?
  if [ "$rc" -eq 1 ]; then echo "ok   not ignored  $1"
  else echo "FAIL ignored      $1 (exit $rc)"; fail=1; fi
}

# Personal data: documents in any letter case and common format, anywhere in the tree
for f in docs/cv.pdf docs/CV.PDF docs/cv.Docx docs/cv.doc docs/cv.docm docs/t.dotx \
  docs/t.dotm docs/cv.odt docs/cv.rtf docs/cv.pages docs/cv.jpg docs/cv.7z docs/cv.rar \
  docs/cv.tar.gz docs/CVS.ZIP docs/f.7Z docs/f.RAR docs/f.TAR.GZ docs/f.tgz 'docs/.~lock.cv.docx#' 'docs/~$cv.docx' apps/web/cv.pdf apps/api/cv.docx \
  apps/api/template.dotx; do
  expect_ignored "$f"
done

# Runtime folders, at the repo root and under apps/api
for d in data uploads storage reports output generated; do
  expect_ignored "$d/x.bin"
  expect_ignored "apps/api/$d/x.bin"
done

# Secrets and local tooling
for f in .env apps/api/.env.local apps/api/prod.env apps/api/.envrc apps/api/server.pem \
  apps/api/server.key apps/api/cert.pfx .npmrc .netrc apps/.mcp.json \
  apps/api/.claude/settings.json apps/api/.claude/agents/x.md .claude/agents/x.md \
  .claude/projects/x.jsonl; do
  expect_ignored "$f"
done

# Hazards that the synthetic-fixtures exception must not re-allow
for f in fixtures/synthetic/.env fixtures/synthetic/x.env fixtures/synthetic/k.pem \
  fixtures/synthetic/a.key fixtures/synthetic/c.pfx fixtures/synthetic/.npmrc \
  fixtures/synthetic/.mcp.json fixtures/synthetic/real.zip fixtures/synthetic/cvs/real.7z \
  fixtures/synthetic/CVS.ZIP 'fixtures/synthetic/templates/~$t.docx' \
  'fixtures/synthetic/cvs/.~lock.a.docx#'; do
  expect_ignored "$f"
done

# Allowed: synthetic fixtures, docs, source folders named like runtime dirs, project config
for f in .env.tpl scripts/check_ignores.sh \
  fixtures/synthetic/x.pdf fixtures/synthetic/x.docx fixtures/synthetic/cvs/a.pdf \
  fixtures/synthetic/templates/t.dotx fixtures/synthetic/cassettes/c.json \
  docs/README.md docs/diagrams/arch.svg docs/diagrams/a.png \
  apps/api/src/reports_app/storage/blob.py apps/api/pyproject.toml \
  apps/web/src/app/reports/page.tsx apps/web/public/logo.svg apps/web/public/icon.png; do
  expect_tracked "$f"
done

exit $fail
