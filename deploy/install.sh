#!/usr/bin/env bash
# Install or update the intel_sensor_kit systemd user service.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_NAME="intel-sensor-kit.service"
UNIT_SRC="$REPO_ROOT/deploy/systemd/$UNIT_NAME"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT_DST="$UNIT_DIR/$UNIT_NAME"
VENV="$REPO_ROOT/.venv"
SKIP_DEPS=0

usage() {
    cat <<EOF
Usage: $0 [--skip-deps]

Installs the Python environment (unless --skip-deps) and the systemd user
service, enables it, and starts it. The service reads:
  $REPO_ROOT/config.local.json
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --skip-deps)
            SKIP_DEPS=1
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

if ! command -v systemctl >/dev/null 2>&1; then
    echo "systemctl is not available; this installer needs systemd." >&2
    exit 1
fi

if [ ! -f "$REPO_ROOT/config.local.json" ]; then
    echo "Missing $REPO_ROOT/config.local.json" >&2
    echo "Create it from config.example.json, edit the kit IPs/MACs and token," >&2
    echo "then rerun this installer." >&2
    exit 1
fi

if [ ! -f "$UNIT_SRC" ]; then
    echo "Missing unit template: $UNIT_SRC" >&2
    exit 1
fi

if [ "$SKIP_DEPS" -eq 0 ]; then
    if [ ! -x "$VENV/bin/python" ]; then
        echo "Creating virtualenv at $VENV"
        python3 -m venv "$VENV"
    fi
    echo "Installing Python dependencies from requirements.txt"
    "$VENV/bin/pip" install -q -r "$REPO_ROOT/requirements.txt"
fi

if [ ! -x "$VENV/bin/python" ]; then
    echo "No virtualenv at $VENV (use without --skip-deps to create it)." >&2
    exit 1
fi

echo "Installing $UNIT_NAME into $UNIT_DIR"
install -d -m 0755 "$UNIT_DIR"
tmp_unit="$(mktemp)"
trap 'rm -f "$tmp_unit"' EXIT
# Replace the template's assumed checkout path with this checkout's real path.
sed "s|%h/src/intel_sensor_kit|$REPO_ROOT|g" "$UNIT_SRC" > "$tmp_unit"
install -m 0644 "$tmp_unit" "$UNIT_DST"

systemctl --user daemon-reload
systemctl --user enable "$UNIT_NAME"
if systemctl --user is-active --quiet "$UNIT_NAME"; then
    systemctl --user restart "$UNIT_NAME"
else
    systemctl --user start "$UNIT_NAME"
fi

if ! loginctl enable-linger "$USER" 2>/dev/null; then
    echo "Warning: could not enable lingering. The service will start after login." >&2
    echo "Run: loginctl enable-linger $USER" >&2
fi

if ! systemctl --user is-active --quiet "$UNIT_NAME"; then
    echo "The service did not start. Check:" >&2
    echo "  systemctl --user status $UNIT_NAME" >&2
    echo "  journalctl --user -u $UNIT_NAME -n 50" >&2
    exit 1
fi

echo "Installed and started $UNIT_NAME"
echo "Status:   systemctl --user status $UNIT_NAME"
echo "Logs:     journalctl --user -u $UNIT_NAME -f"
echo "Uninstall: $REPO_ROOT/deploy/uninstall.sh"
