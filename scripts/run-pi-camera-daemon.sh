#!/usr/bin/env bash
# Keep the Pi camera client running forever.
# It waits for motion, sends analyze/confirm, then re-arms for the next motion.
#
# Usage examples:
#   ./scripts/run-pi-camera-daemon.sh --usb
#   ./scripts/run-pi-camera-daemon.sh --usb --interval 2
#   STOCKD_API=https://stockd.masonlui.com ./scripts/run-pi-camera-daemon.sh --usb
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API="${STOCKD_API:-http://127.0.0.1:8741}"
USE_USB=0
INTERVAL=2
EXTRA=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --usb)
      USE_USB=1
      ;;
    --interval)
      shift
      INTERVAL="${1:-2}"
      ;;
    *)
      EXTRA+=("$1")
      ;;
  esac
  shift
done

if [[ ${#EXTRA[@]} -eq 0 ]]; then
  # Fast doorway in/out + save last frame for demo debugging
  EXTRA=(--confirm --motion-threshold 3 --save-capture /tmp/stockd-last.jpg -v)
fi

echo "Stockd camera daemon"
echo "API: $API"
echo "Mode: $([[ "$USE_USB" -eq 1 ]] && echo 'USB webcam' || echo 'Pi Camera Module')"
echo "Extra args: ${EXTRA[*]}"
echo "Last capture always at: /tmp/stockd-last.jpg"
echo ""

while true; do
  if [[ "$USE_USB" -eq 1 ]]; then
    "$ROOT/scripts/run-pi-camera.sh" --usb --wait-motion "${EXTRA[@]}" || true
  else
    "$ROOT/scripts/run-pi-camera.sh" --wait-motion "${EXTRA[@]}" || true
  fi

  echo "Re-arming motion trigger in ${INTERVAL}s..."
  sleep "$INTERVAL"
done
