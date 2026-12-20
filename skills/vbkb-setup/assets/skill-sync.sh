#!/usr/bin/env bash
# Linux version of skill-sync.ps1, same rules. Only for Claude Code (Claude subscription);
# opencode reads the distributor itself.
# brings the skills from the skills distributor (<memory>/Skills) to ~/.claude/skills at every
# session start. Argument: the path of setup.json (<config folder>/setup.json); the
# distributor is its field "distributor", otherwise the one remembered from the last good run.
# - Folders in the distributor starting with "_" or "." are not skills and are never copied.
# - Every copied skill gets the file .vbkb-managed with the fingerprint of the copy.
# - Changed in the distributor: replaced; the old copy goes to <config folder>/backup/.
# - Changed here by the user: left alone, said once per state of the distributor.
# - A skill here without .vbkb-managed is the user's own: never touched.
# - Gone from the distributor: moved to the backup, unless changed here.
# - Nothing is deleted. Distributor unreachable: nothing happens, silently.
# Lines on the standard output reach Claude.

setup="${1:-}"
base="$HOME/.claude/vbkb"
local_skills="$HOME/.claude/skills"
marker=".vbkb-managed"
today="$(date +%Y-%m-%d)"

fingerprint() {
  # SHA-256 over relative path and content of every file, without the marker.
  [ -d "$1" ] || return 0
  ( cd "$1" && find . -type f ! -name "$marker" -print0 | LC_ALL=C sort -z |
      while IFS= read -r -d '' f; do printf '%s|%s\n' "${f#./}" "$(sha256sum "$f" | cut -d' ' -f1)"; done
  ) | sha256sum | cut -d' ' -f1
}
free_name() {
  local p="$1" n=2
  [ -e "$p" ] || { printf '%s' "$p"; return; }
  while [ -e "$p-$n" ]; do n=$((n + 1)); done
  printf '%s' "$p-$n"
}
to_backup() {
  local target
  target="$(free_name "$backup/$(basename "$1").$today")"
  mkdir -p "$backup" && mv "$1" "$target" && printf '%s' "$target"
}
install_skill() {
  # Copy completely to a temporary folder first, then swap; the old copy goes to the backup.
  local ready saved=""
  ready="$(mktemp -d)/skill" || return 1
  cp -R "$1" "$ready" || { rm -rf "$(dirname "$ready")"; return 1; }
  if [ -e "$2" ]; then saved="$(to_backup "$2")" || { rm -rf "$(dirname "$ready")"; return 1; }; fi
  if ! mv "$ready" "$2"; then
    [ -n "$saved" ] && [ ! -e "$2" ] && mv "$saved" "$2"
    rm -rf "$(dirname "$ready")"; return 1
  fi
  rm -rf "$(dirname "$ready")"
  fingerprint "$2" > "$2/$marker"
}
said_once() {
  # True if this message was already given for this state; otherwise remembers it.
  local file="$base/said.txt" line="$1|$2"
  mkdir -p "$base"
  grep -qxF -- "$line" "$file" 2>/dev/null && return 0
  { grep -v -- "^$1|" "$file" 2>/dev/null; printf '%s\n' "$line"; } > "$file.tmp" && mv "$file.tmp" "$file"
  return 1
}

distributor=""
if [ -n "$setup" ] && [ -f "$setup" ]; then
  distributor="$(sed -n 's/^[[:space:]]*"distributor"[[:space:]]*:[[:space:]]*"\(.*\)".*/\1/p' "$setup" | head -n 1)"
fi
[ -n "$distributor" ] || distributor="$(cat "$base/distributor.txt" 2>/dev/null)"
[ -n "$distributor" ] && [ -d "$distributor" ] || exit 0

names=()
for d in "$distributor"/*/; do
  d="${d%/}"; n="$(basename "$d")"
  case "$n" in _*|.*) continue ;; esac
  [ -f "$d/SKILL.md" ] && names+=("$n")
done
if [ "${#names[@]}" -eq 0 ]; then
  echo "There is no skill in the skills distributor $distributor (empty or wrong path?). Nothing synced, nothing moved."
  exit 0
fi
state="$(head -n 1 "$distributor/_stand.txt" 2>/dev/null)"; [ -n "$state" ] || state="unknown"
if [ -n "$setup" ]; then backup="$(dirname "$setup")/backup"; else backup="$base/backup"; fi
mkdir -p "$local_skills" "$base"

for n in "${names[@]}"; do
  src="$distributor/$n"; here="$local_skills/$n"
  if [ ! -e "$here" ]; then install_skill "$src" "$here"; continue; fi
  if [ ! -f "$here/$marker" ]; then
    said_once "own:$n" "$state" || echo "Your own skill $n has the name of a shipped skill; it is left as it is and the shipped one is not installed."
    continue
  fi
  installed="$(cat "$here/$marker")"
  if [ "$(fingerprint "$here")" != "$installed" ]; then
    if [ "$(fingerprint "$src")" != "$installed" ]; then
      said_once "changed:$n" "$state" || echo "Skill $n was changed on this computer and is left as it is; the shipped version is newer (state $state). To get it: delete the folder $here, the next start brings it."
    fi
    continue
  fi
  [ "$(fingerprint "$src")" != "$installed" ] && install_skill "$src" "$here"
done

for d in "$local_skills"/*/; do
  d="${d%/}"; n="$(basename "$d")"
  [ -f "$d/$marker" ] || continue
  printf '%s\n' "${names[@]}" | grep -qxF -- "$n" && continue
  if [ "$(fingerprint "$d")" != "$(cat "$d/$marker")" ]; then
    said_once "gone:$n" "$state" || echo "Skill $n is no longer shipped, but was changed on this computer; it is left as it is."
    continue
  fi
  to="$(to_backup "$d")" && echo "Skill $n is no longer shipped; it was moved to $to."
done

printf '%s' "$state" > "$base/skill-state.txt"
printf '%s' "$distributor" > "$base/distributor.txt"
exit 0
