#!/usr/bin/env bash
# Symlink devkit rules into ~/.claude/rules as devkit-<name>.md.
# Usage: install-rules.sh [--uninstall]
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RULES_DIR="$REPO/rules"
DEST="$HOME/.claude/rules"

case "${1:-}" in
  "") mode=install ;;
  --uninstall) mode=uninstall ;;
  *) echo "usage: $0 [--uninstall]" >&2; exit 2 ;;
esac

if [ "$mode" = install ]; then
  mkdir -p "$DEST"
  for f in "$RULES_DIR"/*.md; do
    name="devkit-$(basename "$f")"
    ln -sfn "$f" "$DEST/$name"
    echo "linked $name -> $f"
  done
else
  [ -d "$DEST" ] || exit 0
  for link in "$DEST"/devkit-*; do
    [ -L "$link" ] || continue
    target="$(readlink "$link")"
    case "$target" in
      "$RULES_DIR"/*) rm "$link"; echo "removed $(basename "$link")" ;;
    esac
  done
fi
