#!/usr/bin/env bash
# usage: release-notes.sh version | notes <git-range> <version> [existing-body-file] [--release]   (needs GH_TOKEN, GITHUB_REPOSITORY)
set -euo pipefail
repo="${GITHUB_REPOSITORY:?}"

case "${1:?}" in
  version)
    ym=$(date +%Y.%m)
    titles=$(gh pr list -R "$repo" --base a4i/main --state merged --search "Release in:title" --limit 100 --json title --jq '.[].title')
    last=$({ printf '%s\n' "$titles" | sed -nE "s/^Release ${ym}\.([0-9]+)\$/\1/p"; git tag -l "release-${ym}.*" | sed -nE "s/^release-${ym}\.([0-9]+)\$/\1/p"; } | sort -n | tail -1)
    printf '%s.%02d\n' "$ym" $((10#${last:-0} + 1))
    ;;
  notes)
    : "${2:?}" "${3:?}"
    shift
    exec python3 "$(dirname "$0")/release_notes.py" "$@"
    ;;
  *)
    echo "usage: $0 version | notes <git-range> <version>" >&2
    exit 2
    ;;
esac
