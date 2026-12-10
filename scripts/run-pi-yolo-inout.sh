#!/usr/bin/env bash
# YOLO doorway in/out tracker → Stockd inventory.
# Usage:
#   ./scripts/run-pi-yolo-inout.sh
#   ./scripts/run-pi-yolo-inout.sh --model best.pt
#   ./scripts/run-pi-yolo-inout.sh --no-sync
#   STOCKD_API=https://stockd.masonlui.com ./scripts/run-pi-yolo-inout.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CLIENT_DIR="$ROOT/hardware/raspberry_pi"
API="${STOCKD_API:-https://stockd.masonlui.com}"
EXTRA=()

for arg in "$@"; do
  EXTRA+=("$arg")
done

cd "$CLIENT_DIR"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  pip install -r requirements.txt
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

python -c "import ultralytics" 2>/dev/null || {
  echo "Installing ultralytics (first time)…"
  pip install -r requirements-yolo.txt
}

CMD=(python yolo_inout.py --camera 0 --show --api "$API")
if [[ ${#EXTRA[@]} -gt 0 ]]; then
  CMD+=("${EXTRA[@]}")
fi

echo "Running: ${CMD[*]}"
exec "${CMD[@]}"
