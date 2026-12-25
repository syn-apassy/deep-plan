#!/usr/bin/env bash
# Install the OpenCode port of deep-plan.
#
# Usage:
#   ./install.sh                  # global: ~/.config/opencode (or $XDG_CONFIG_HOME/opencode)
#   ./install.sh --project DIR    # one project: DIR/.opencode
#   ./install.sh --copy           # copy files instead of creating symlinks
#   ./install.sh --uninstall      # remove what this script installed (add --project DIR for a project)
#
# Installs:
#   skills/deep-plan/                     -> <target>/skills/deep-plan
#   agents/deep-plan-reviewer.md          -> <target>/agents/
#   agents/deep-plan-section-writer.md    -> <target>/agents/
#   commands/deep-plan.md                 -> <target>/commands/
#
# The script never overwrites a file or directory that it did not create.
# A symlink that points into this repo is treated as ours.

set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
TARGET="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
MODE="link"
ACTION="install"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --project)
            [[ $# -ge 2 ]] || { echo "error: --project needs a directory" >&2; exit 2; }
            TARGET="$(cd "$2" && pwd)/.opencode"
            shift 2
            ;;
        --copy) MODE="copy"; shift ;;
        --uninstall) ACTION="uninstall"; shift ;;
        -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
        *) echo "error: unknown argument: $1" >&2; exit 2 ;;
    esac
done

ITEMS=(
    "skills/deep-plan"
    "agents/deep-plan-reviewer.md"
    "agents/deep-plan-section-writer.md"
    "commands/deep-plan.md"
)

is_ours() {
    # True if $1 is a symlink into $SRC, or a copy marked by this script.
    local dest="$1"
    if [[ -L "$dest" ]]; then
        [[ "$(readlink "$dest")" == "$SRC"/* ]]
        return
    fi
    [[ -e "$dest.deep-plan-installed" ]]
}

if [[ "$ACTION" == "uninstall" ]]; then
    for item in "${ITEMS[@]}"; do
        dest="$TARGET/$item"
        if [[ -e "$dest" || -L "$dest" ]]; then
            if is_ours "$dest"; then
                rm -rf "$dest" "$dest.deep-plan-installed"
                echo "removed  $dest"
            else
                echo "skipped  $dest (not installed by this script)"
            fi
        fi
    done
    exit 0
fi

command -v uv >/dev/null 2>&1 || echo "warning: uv is not installed. deep-plan needs it: https://docs.astral.sh/uv/" >&2
command -v jq >/dev/null 2>&1 || echo "warning: jq is not installed. validate-env.sh needs it." >&2

# Check every destination first so a conflict does not leave a partial install.
for item in "${ITEMS[@]}"; do
    dest="$TARGET/$item"
    if [[ -e "$dest" || -L "$dest" ]] && ! is_ours "$dest"; then
        echo "error: $dest exists and was not installed by this script. Move it away and re-run." >&2
        exit 1
    fi
done

for item in "${ITEMS[@]}"; do
    src="$SRC/$item"
    dest="$TARGET/$item"
    mkdir -p "$(dirname "$dest")"
    if [[ -e "$dest" || -L "$dest" ]]; then
        rm -rf "$dest" "$dest.deep-plan-installed"
    fi
    if [[ "$MODE" == "link" ]]; then
        ln -s "$src" "$dest"
    else
        cp -R "$src" "$dest"
        rm -rf "$dest/.venv"
        touch "$dest.deep-plan-installed"
    fi
    echo "installed $dest"
done

echo
echo "Done. In OpenCode, run: /deep-plan path/to/spec.md"
