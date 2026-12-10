#!/usr/bin/env bash
# Run the Stockd camera client on a Raspberry Pi.
# Usage:
#   ./scripts/run-pi-camera.sh                  # CSI Picamera2 → local API, dry-run
#   ./scripts/run-pi-camera.sh --confirm        # apply inventory changes
#   ./scripts/run-pi-camera.sh --usb            # USB webcam index 0
#   STOCKD_API=https://stockd.masonlui.com ./scripts/run-pi-camera.sh --confirm
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CLIENT_DIR="$ROOT/hardware/raspberry_pi"
API="${STOCKD_API:-http://127.0.0.1:8741}"
USE_USB=0
EXTRA=()

for arg in "$@"; do
  if [[ "$arg" == "--usb" ]]; then
    USE_USB=1
  else
    EXTRA+=("$arg")
  fi
done

cd "$CLIENT_DIR"

if [[ ! -d .venv ]]; then
  echo "Creating venv in $CLIENT_DIR ..."
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install -r requirements.txt
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

# Prefer system picamera2 on Raspberry Pi OS if present
if python3 -c "import picamera2" 2>/dev/null; then
  echo "picamera2: available"
else
  echo "picamera2: not in this Python — CSI cam needs: sudo apt install -y python3-picamera2"
  echo "           (or use --usb for a USB webcam)"
fi

echo "API: $API"
curl -sf "$API/api/health" >/dev/null || {
  echo "Backend not reachable at $API/api/health"
  echo "Start Stockd on the Pi (./scripts/start-on-pi.sh) or set STOCKD_API to Railway."
  exit 1
}

if [[ ${#EXTRA[@]} -eq 0 ]]; then
  EXTRA=(--dry-run)
fi

if [[ "$USE_USB" -eq 1 ]]; then
  echo "Using USB webcam (--camera 0)"
  exec python client.py --api "$API" --camera 0 "${EXTRA[@]}"
fi

echo "Using Pi Camera Module (--picamera)"
exec python client.py --api "$API" --picamera "${EXTRA[@]}"
