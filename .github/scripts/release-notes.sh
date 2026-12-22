#!/usr/bin/env bash
# usage: release-notes.sh version | notes <git-range> <version>   (needs GH_TOKEN, GITHUB_REPOSITORY)
set -euo pipefail
repo="${GITHUB_REPOSITORY:?}"

case "${1:?}" in
  version)
    ym=$(date +%Y.%m)
    last=$(gh pr list -R "$repo" --base a4i/main --state merged --search "Release in:title" --limit 100 --json title --jq '.[].title' | sed -nE "s/^Release ${ym}\.([0-9]+)\$/\1/p" | sort -n | tail -1)
    printf '%s.%02d\n' "$ym" $((10#${last:-0} + 1))
    ;;
  notes)
    range="${2:?}"
    version="${3:?}"
    prs=$(git log --format=%s "$range" | sed -nE 's/^Merge pull request #([0-9]+) from .*|.*\(#([0-9]+)\)$/\1\2/p' | sort -un)
    issues=$(
      for pr in $prs; do
        gh api graphql -F number="$pr" -f query='
          query($number: Int!) {
            repository(owner: "'"${repo%/*}"'", name: "'"${repo#*/}"'") {
              pullRequest(number: $number) {
                closingIssuesReferences(first: 10) { nodes { url } }
              }
            }
          }' --jq '.data.repository.pullRequest.closingIssuesReferences.nodes[].url' 2>/dev/null | grep '^https://' || true
      done | sort -u
    )
    echo "## Release $version"
    echo
    if [ -n "$issues" ]; then
      printf '%s\n' "$issues" | sed 's/^/- /'
    elif [ -n "$prs" ]; then
      echo "No linked issues in this release."
    else
      echo "No changes since the last release."
    fi
    ;;
  *)
    echo "usage: $0 version | notes <git-range> <version>" >&2
    exit 2
    ;;
esac
