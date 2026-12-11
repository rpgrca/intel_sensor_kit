#!/usr/bin/env bash
# Remove the intel_sensor_kit systemd user service.
# Data and configuration are kept unless --purge is given.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_NAME="intel-sensor-kit.service"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT_DST="$UNIT_DIR/$UNIT_NAME"
PURGE=0

usage() {
    cat <<EOF
Usage: $0 [--purge]

Stops and disables the user service and removes its unit file.
History, config.local.json, and the virtualenv are kept by default.

  --purge   Also delete the SQLite state directory and .venv.
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --purge)
            PURGE=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [ "$(id -u)" -eq 0 ]; then
    echo "Run this as your normal user, not with sudo/root." >&2
    exit 1
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now "$UNIT_NAME" 2>/dev/null || true
fi

if [ -f "$UNIT_DST" ]; then
    rm -f "$UNIT_DST"
    echo "Removed $UNIT_DST"
else
    echo "Unit file not present: $UNIT_DST"
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
fi

if [ "$PURGE" -eq 1 ]; then
    STATE_DIR="$HOME/.local/state/intel_sensor_kit"
    if [ -d "$STATE_DIR" ]; then
        echo "Removing state directory: $STATE_DIR"
        rm -rf "$STATE_DIR"
    fi
    if [ -d "$REPO_ROOT/.venv" ]; then
        echo "Removing virtualenv: $REPO_ROOT/.venv"
        rm -rf "$REPO_ROOT/.venv"
    fi
fi

if [ "$PURGE" -eq 0 ]; then
    echo "Service removed. Kept:"
    [ -f "$REPO_ROOT/config.local.json" ] && echo "  $REPO_ROOT/config.local.json"
    echo "  $HOME/.local/state/intel_sensor_kit"
    echo "  $REPO_ROOT/.venv"
else
    echo "Service removed, including state directory and virtualenv."
    [ -f "$REPO_ROOT/config.local.json" ] && echo "Kept config: $REPO_ROOT/config.local.json"
fi
echo "Lingering is left enabled; disable it with: loginctl disable-linger $USER"
