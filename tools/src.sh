#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Check out the sources build/pins.txt names as git worktrees at build/src/<name>, at the pinned commit.
# usage: tools/src.sh <name>...       (prints each worktree's path)
#        tools/src.sh --all
# A worktree of a submodule's variant shares that submodule's objects; any other repository is kept bare in
# $BCD_CACHE/git (default ~/.cache/bcd/git), and only the pinned commit and its parent (the upstream commit a fork's
# change sits on) are fetched. A worktree with local changes is refused: commit them to the fork and update the pin. Submodules of a worktree are checked out too.
set -euo pipefail
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PINS="$R/build/pins.txt"
CACHE="${BCD_CACHE:-$HOME/.cache/bcd}"

pin() { awk -v n="$1" '$1 == n && $1 !~ /^#/ { print $2, $3 }' "$PINS"; }

checkout() {
    local name="$1" repo commit gitdir wt="$R/build/src/$1"
    read -r repo commit <<< "$(pin "$name")"
    [ -n "${commit:-}" ] || { echo "tools/src.sh: $name is not in build/pins.txt" >&2; exit 1; }
    if [ -d "$R/$repo" ] && [ -e "$R/$repo/.git" ]; then
        gitdir="$R/$repo"
        git -C "$gitdir" cat-file -e "$commit^{commit}" 2>/dev/null || git -C "$gitdir" fetch -q origin "$commit"
    else
        gitdir="$CACHE/git/$(basename "$repo").git"
        [ -d "$gitdir" ] || git init -q --bare "$gitdir"
        git -C "$gitdir" cat-file -e "$commit^{commit}" 2>/dev/null || git -C "$gitdir" fetch -q --depth=2 "$repo" "$commit"
    fi
    if [ ! -e "$wt/.git" ]; then
        mkdir -p "$(dirname "$wt")"
        git -C "$gitdir" worktree prune
        git -C "$gitdir" worktree add -q --detach "$wt" "$commit"
    elif [ "$(git -C "$wt" rev-parse HEAD)" != "$commit" ]; then
        [ -z "$(git -C "$wt" status --porcelain --untracked-files=no --ignore-submodules=dirty)" ] \
            || { echo "tools/src.sh: build/src/$name has local changes; commit them to the fork and update build/pins.txt" >&2; exit 1; }
        git -C "$gitdir" cat-file -e "$commit^{commit}"
        git -C "$wt" checkout -q --detach "$commit"
    fi
    [ -z "$(git -C "$wt" status --porcelain --untracked-files=no --ignore-submodules=dirty)" ] \
        || { echo "tools/src.sh: build/src/$name has local changes; commit them to the fork and update build/pins.txt" >&2; exit 1; }
    if [ -f "$wt/.gitmodules" ]; then
        git -C "$wt" submodule update -q --init --recursive
    fi
    echo "$wt"
}

if [ "${1:-}" = --all ]; then
    set -- $(awk '$1 !~ /^#/ && NF == 3 { print $1 }' "$PINS")
fi
for name in "$@"; do checkout "$name"; done
