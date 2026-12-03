#!/bin/sh
# Link every skill in ./skills into ~/.claude/skills (re-run safe).
set -e
here="$(cd "$(dirname "$0")" && pwd)"
dest="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
mkdir -p "$dest"
for d in "$here"/skills/*/; do
  name="$(basename "$d")"
  if [ -e "$dest/$name" ] && [ ! -L "$dest/$name" ]; then
    echo "skip $name: $dest/$name exists and is not a link"; continue
  fi
  ln -sfn "${d%/}" "$dest/$name"
  echo "linked $name"
done
