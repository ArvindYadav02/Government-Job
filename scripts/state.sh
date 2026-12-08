#!/usr/bin/env bash
set -euo pipefail
branch=radar-state
worktree="$RUNNER_TEMP/radar-state"
case "$1" in
  restore)
    mkdir -p state
    if git ls-remote --exit-code --heads origin "$branch"; then
      git fetch --depth=1 origin "$branch"
      git worktree add --detach "$worktree" FETCH_HEAD
      cp "$worktree/radar.sqlite" state/radar.sqlite
    else
      result=$?
      if [ "$result" -ne 2 ]; then exit "$result"; fi
      git worktree add --detach "$worktree" HEAD
      git -C "$worktree" checkout --orphan "$branch"
      git -C "$worktree" rm -rf .
    fi
    ;;
  save)
    cp state/radar.sqlite "$worktree/radar.sqlite"
    git -C "$worktree" add radar.sqlite
    if ! git -C "$worktree" diff --cached --quiet; then
      git -C "$worktree" -c user.name=github-actions -c user.email=41898282+github-actions[bot]@users.noreply.github.com commit -m "Update recruitment state"
      git -C "$worktree" push origin "HEAD:refs/heads/$branch"
    fi
    ;;
  *) exit 2 ;;
esac

