#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_SRC="$REPO_DIR/bin/krom-rgb"
BIN_DST="$HOME/.local/bin/krom-rgb"
UDEV_SRC="$REPO_DIR/udev/70-krom-rgb.rules"
UDEV_DST="/etc/udev/rules.d/70-krom-rgb.rules"
HOOK_SRC="$REPO_DIR/hooks/50-krom-rgb-theme"
SYSTEMD_SRC="$REPO_DIR/systemd/krom-rgb-voxtype.service"
SYSTEMD_DIR="$HOME/.config/systemd/user"
SYSTEMD_DST="$SYSTEMD_DIR/krom-rgb-voxtype.service"

USAGE="Usage: ./install.sh [--udev] [--hooks] [--voxtype] [--orca-plugin] [--all]"
DO_UDEV=0
DO_HOOKS=0
DO_VOXTYPE=0
DO_ORCA=0
for arg in "$@"; do
  case "$arg" in
    --udev) DO_UDEV=1 ;;
    --hooks) DO_HOOKS=1 ;;
    --voxtype) DO_VOXTYPE=1 ;;
    --orca-plugin) DO_ORCA=1 ;;
    --all) DO_UDEV=1; DO_HOOKS=1; DO_VOXTYPE=1; DO_ORCA=1 ;;
    -h|--help) echo "$USAGE"; exit 0 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
done

# Keeps a copy of a file of yours before replacing it.
keep_copy() {
  if [[ -f "$2" && ! -L "$2" ]] && ! cmp -s "$1" "$2"; then
    mv --backup=numbered "$2" "$2.bak"
    echo "[INFO] Your previous file is now $2.bak"
  fi
}

mkdir -p "$HOME/.local/bin"
chmod +x "$BIN_SRC" "$HOOK_SRC"
keep_copy "$BIN_SRC" "$BIN_DST"
ln -sfn "$BIN_SRC" "$BIN_DST"
echo "[OK] Symlink installed: $BIN_DST -> $BIN_SRC"

if [[ "$DO_UDEV" -eq 1 ]]; then
  sudo install -m 644 "$UDEV_SRC" "$UDEV_DST"
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=hidraw
  echo "[OK] udev rule installed and reloaded: $UDEV_DST"
  echo "[INFO] If you had an earlier rule, plug the keyboard in again: until then, it keeps the access it had."
elif [[ ! -f "$UDEV_DST" ]]; then
  echo "[INFO] Missing udev rule ($UDEV_DST). Run: ./install.sh --udev"
elif ! cmp -s "$UDEV_SRC" "$UDEV_DST"; then
  echo "[WARN] The udev rule in $UDEV_DST is not the one in this version, and may give more access. Run: ./install.sh --udev" >&2
else
  echo "[OK] udev rule already in place: $UDEV_DST"
fi

if [[ "$DO_HOOKS" -eq 1 ]]; then
  if command -v omarchy >/dev/null 2>&1; then
    omarchy hook install theme-set "$HOOK_SRC"
    omarchy hook install post-boot "$HOOK_SRC"
  else
    echo "[WARN] 'omarchy' command not found; skipping hooks." >&2
  fi
fi

if [[ "$DO_VOXTYPE" -eq 1 ]]; then
  mkdir -p "$SYSTEMD_DIR"
  keep_copy "$SYSTEMD_SRC" "$SYSTEMD_DST"
  cp --remove-destination "$SYSTEMD_SRC" "$SYSTEMD_DST"
  systemctl --user daemon-reload
  systemctl --user enable --now krom-rgb-voxtype.service
  echo "[OK] systemd user service installed and running: $SYSTEMD_DST"
fi

if [[ "$DO_ORCA" -eq 1 ]]; then
  ORCA_PLUGIN_SRC="$REPO_DIR/orca-plugin"
  # orca-ide, not orca: on many Linux systems orca is the GNOME screen reader.
  if command -v orca-ide >/dev/null 2>&1; then
    orca-ide plugin validate "$ORCA_PLUGIN_SRC" >/dev/null
    orca-ide plugin install "$ORCA_PLUGIN_SRC" || {
      echo "[INFO] To approve the plugin in Orca, run the command with --approve shown above." >&2
    }
  else
    echo "[WARN] 'orca-ide' command not found; skipping the Orca plugin." >&2
  fi
fi
