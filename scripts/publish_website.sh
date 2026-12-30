#!/usr/bin/env bash
#
# @Author: Andreas Paepcke
# @Date: 2026-12-29
# @File: publish_website.sh
# @Last Modified by: Andreas Paepcke
# @Last Modified time: 2026-12-29 18:39:40
#
# Publishes the Musikey web pages (web/musikey), including the demo videos, to
# https://dresl.org/Musikey/ : copies the site files into the web site's git
# repository, commits, and pushes.
#
# Run from the project root:
#
#     scripts/publish_website.sh                  # default commit message
#     scripts/publish_website.sh "Fix typo"       # your own commit message
#     scripts/publish_website.sh -n               # dry run: show what would happen
#
# The target folder can be overridden with the environment variable MUSIKEY_SITE_DIR.
# The videos (web/musikey/assets/*.mp4) are not in this project's git repository,
# so publish from a machine that has them.

set -euo pipefail

DEST="${MUSIKEY_SITE_DIR:-/Users/paepcke/Memos/Travel/Blogging/Musikey}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../web/musikey" && pwd)"
EXCLUDES=(--exclude=.DS_Store --exclude='*.afphoto*' --exclude=raw)

DRY=0
if [[ "${1:-}" == "-n" ]]; then
    DRY=1
    shift
fi
MSG="${1:-Update Musikey web pages}"

# Refuse to publish a page that links to a local file which is not there.
MISSING=0
while IFS= read -r ref; do
    if [[ ! -f "$SRC/$ref" ]]; then
        echo "Missing: $ref (linked from index.html)" >&2
        MISSING=1
    fi
done < <(grep -oE '(src|href|poster)="[^"#]+"' "$SRC/index.html" \
             | sed -E 's/^[a-z]+="//; s/"$//' | grep -vE '^(https?:|mailto:)')
if [[ $MISSING -eq 1 ]]; then
    exit 1
fi

# The destination must be inside a git repository.
PARENT="$(dirname "$DEST")"
if [[ ! -d "$PARENT" ]]; then
    echo "Web site repository folder not found: $PARENT" >&2
    exit 1
fi
if ! REPO="$(git -C "$PARENT" rev-parse --show-toplevel 2>/dev/null)"; then
    echo "$PARENT is not inside a git repository" >&2
    exit 1
fi

echo "Source:      $SRC"
echo "Destination: $DEST"
echo "Repository:  $REPO"

# Files removed from web/musikey are left on the site; delete those by hand.
if [[ $DRY -eq 1 ]]; then
    rsync -avn "${EXCLUDES[@]}" "$SRC/" "$DEST/"
    echo "Dry run: nothing copied, committed or pushed."
    exit 0
fi

rsync -av "${EXCLUDES[@]}" "$SRC/" "$DEST/"

# Stop if the web repository's ignore rules would leave a video out.
for v in "$DEST"/assets/*.mp4; do
    [[ -e "$v" ]] || continue
    if git -C "$REPO" check-ignore -q "$v"; then
        echo "The web repository ignores $v; nothing committed." >&2
        exit 1
    fi
done

git -C "$REPO" add -A -- "$DEST"
if git -C "$REPO" diff --cached --quiet -- "$DEST"; then
    echo "No new changes to commit."
else
    git -C "$REPO" commit -m "$MSG" -- "$DEST"
fi
# Push even without a new commit, in case an earlier push failed.
git -C "$REPO" push
echo "Published. Check https://dresl.org/Musikey/"
