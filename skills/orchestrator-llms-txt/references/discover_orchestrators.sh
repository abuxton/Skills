#!/usr/bin/env bash
# discover_orchestrators.sh — list the orchestrators in a repository and their entry points.
#
# Read-only: it never runs a target, task or script. It only reads files and asks
# make/task to print their own target lists.
#
# Usage:
#   discover_orchestrators.sh [REPO_ROOT]
#
# Output: one tab-separated line per finding:
#   <kind>\t<path>\t<entry-point>\t<description>
# where kind is one of: make, task, bash.
set -euo pipefail

ROOT="${1:-.}"
cd "$ROOT"

log_warn() { echo "⚠ $*" >&2; }

PRUNE=(-name .git -o -name node_modules -o -name vendor -o -name .terraform -o -name tmp -o -name .venv -o -name dist -o -name build)

find_files() {
  find . \( "${PRUNE[@]}" \) -prune -o -type f \( "$@" \) -print 2>/dev/null | sed 's|^\./||' | sort
}

# --- Make --------------------------------------------------------------------
discover_make() {
  local file target desc
  while IFS= read -r file; do
    [[ -n "$file" ]] || continue
    # Targets: lines like "name: deps" that are not variable assignments or special targets.
    # A trailing "## text" comment is used as the description (common self-documenting style).
    grep -E '^[A-Za-z0-9_./%-]+[[:space:]]*:([^=]|$)' "$file" 2>/dev/null \
      | grep -vE '^\.(PHONY|SUFFIXES|DEFAULT|PRECIOUS|INTERMEDIATE|SECONDARY|SILENT|IGNORE|ONESHELL|EXPORT_ALL_VARIABLES|NOTPARALLEL|DELETE_ON_ERROR)' \
      | while IFS= read -r line; do
          target="${line%%:*}"
          target="${target%"${target##*[![:space:]]}"}"
          desc=""
          if [[ "$line" == *"##"* ]]; then
            desc="${line#*##}"
            desc="${desc#"${desc%%[![:space:]]*}"}"
          fi
          printf 'make\t%s\t%s\t%s\n' "$file" "$target" "$desc"
        done
  done < <(find_files -name Makefile -o -name makefile -o -name GNUmakefile -o -name '*.mk')
}

# --- Task (taskfile.dev) -----------------------------------------------------
discover_task() {
  local file out
  while IFS= read -r file; do
    [[ -n "$file" ]] || continue
    if command -v task >/dev/null 2>&1; then
      # --list-all includes tasks without a desc; --json gives stable parsing.
      if out="$(task --taskfile "$file" --list-all --json 2>/dev/null)" && command -v jq >/dev/null 2>&1; then
        jq -r --arg f "$file" '.tasks[] | ["task", $f, .name, (.desc // "")] | @tsv' <<<"$out"
        continue
      fi
      task --taskfile "$file" --list-all 2>/dev/null \
        | sed -nE 's/^\* ([^:]+):[[:space:]]*(.*)$/\1\t\2/p' \
        | while IFS=$'\t' read -r name desc; do printf 'task\t%s\t%s\t%s\n' "$file" "$name" "$desc"; done
    else
      log_warn "task CLI not found; parsing $file without it (includes and dynamic tasks are not resolved)"
      # Fallback: top-level keys under "tasks:" indented by exactly two spaces.
      awk '/^tasks:/{in_t=1; next} in_t && /^[^[:space:]#]/{in_t=0} in_t && /^  [A-Za-z0-9_:.-]+:/{sub(/^  /,""); sub(/:.*/,""); print}' "$file" \
        | while IFS= read -r name; do printf 'task\t%s\t%s\t\n' "$file" "$name"; done
    fi
  done < <(find_files -name Taskfile.yml -o -name Taskfile.yaml -o -name taskfile.yml -o -name taskfile.yaml \
             -o -name Taskfile.dist.yml -o -name Taskfile.dist.yaml)
}

# --- Bash / sh scripts -------------------------------------------------------
discover_bash() {
  local file first desc flags
  while IFS= read -r file; do
    [[ -n "$file" ]] || continue
    first="$(head -n1 "$file" 2>/dev/null || true)"
    case "$first" in
      '#!'*bash*|'#!'*/sh|'#!'*' sh'|'#!'*zsh*) ;;
      *) [[ "$file" == *.sh || "$file" == *.bash ]] || continue ;;
    esac
    # Only executables or *.sh / *.bash files count as orchestrators.
    if [[ ! -x "$file" && "$file" != *.sh && "$file" != *.bash ]]; then continue; fi
    # Description: first comment line after the shebang that is not blank or a shellcheck directive.
    desc="$(sed -n '2,15p' "$file" | grep -E '^#[[:space:]]*[^[:space:]!]' | grep -v 'shellcheck' | head -n1 | sed -E 's/^#[[:space:]]*//' || true)"
    flags=""
    grep -qE -- '--dry-run|DRY_RUN|--dryrun|-n\)' "$file" 2>/dev/null && flags="[dry-run supported] "
    # A file that other scripts source (". lib/x.sh" or "source lib/x.sh") is a library, not an entry point.
    local users
    users="$(grep -rlE "^[[:space:]]*(\.|source)[[:space:]]+[\"']?([^[:space:]]*/)?$(basename "$file")([\"'[:space:]]|$)" \
               --include='*.sh' --include='*.bash' . 2>/dev/null | grep -vc "^\./$file$" || true)"
    [[ "$users" =~ ^[0-9]+$ ]] && (( users > 0 )) && flags="[library: sourced by ${users} script(s)] ${flags}"
    printf 'bash\t%s\t%s\t%s%s\n' "$file" "$(basename "$file")" "$flags" "$desc"
  done < <(find_files -name '*.sh' -o -name '*.bash' -o -perm -u+x)
}

discover_make
discover_task
discover_bash
