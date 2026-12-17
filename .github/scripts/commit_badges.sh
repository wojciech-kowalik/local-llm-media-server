#!/usr/bin/env bash
# Publishes the badges in .github/badges to the `badges` branch (bot commit, no CI re-run). `main` requires pull requests,
# so badges cannot be committed there; the README links to the raw files on the `badges` branch instead.
# Retries when another workflow pushed first.
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
src="$repo/.github/badges"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

wt=$(mktemp -d)
trap 'git worktree remove --force "$wt" 2>/dev/null || true' EXIT

for attempt in 1 2 3; do
  git worktree remove --force "$wt" 2>/dev/null || true
  if git fetch -q origin badges 2>/dev/null; then
    git worktree add -q -B badges "$wt" origin/badges
  else                                                   # first run: create an empty orphan branch
    git worktree add -q --detach "$wt"
    git -C "$wt" checkout -q --orphan badges
    git -C "$wt" rm -rfq . 2>/dev/null || true
  fi
  cp "$src"/*.svg "$wt"/
  git -C "$wt" add -A
  git -C "$wt" diff --cached --quiet && exit 0
  git -C "$wt" commit -q -m "ci: update badges [skip ci]"
  git -C "$wt" push -q origin badges && exit 0
  sleep $((attempt * 3))
done
exit 1
