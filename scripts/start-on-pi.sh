#!/usr/bin/env bash
# Start Stockd backend + frontend + public Cloudflare tunnel on the Pi.
# Usage: from repo root → ./scripts/start-on-pi.sh
#
# Note: quick tunnels get a NEW https://….trycloudflare.com URL each start.
# For a permanent URL you'd need a Cloudflare named tunnel later.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
TUNNEL_LOG="${TMPDIR:-/tmp}/stockd-cloudflared.log"

echo "Repo: $ROOT"

# Prefer nvm Node 22+ when available (Vite needs Node 20+)
if [[ -s "$HOME/.nvm/nvm.sh" ]]; then
  # shellcheck disable=SC1091
  source "$HOME/.nvm/nvm.sh"
  nvm use 22 >/dev/null 2>&1 || nvm use default >/dev/null 2>&1 || true
fi
echo "Node: $(node -v 2>/dev/null || echo 'not found')"

if [[ ! -d backend/.venv ]]; then
  echo "Creating backend venv..."
  python3 -m venv backend/.venv
  # shellcheck disable=SC1091
  source backend/.venv/bin/activate
  pip install -r backend/requirements.txt
else
  # shellcheck disable=SC1091
  source backend/.venv/bin/activate
fi

if [[ ! -d frontend/node_modules ]]; then
  echo "Installing frontend deps..."
  (cd frontend && npm install)
fi

cleanup() {
  echo "Stopping Stockd..."
  kill "${BACKEND_PID:-}" "${FRONTEND_PID:-}" "${TUNNEL_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting backend on :8741 ..."
(
  cd backend
  # shellcheck disable=SC1091
  source .venv/bin/activate
  exec uvicorn app.main:app --host 0.0.0.0 --port 8741
) &
BACKEND_PID=$!

echo "Starting frontend on :5174 ..."
(
  cd frontend
  exec npm run dev -- --host 0.0.0.0 --port 5174
) &
FRONTEND_PID=$!

# Wait until frontend answers before opening the tunnel
echo "Waiting for frontend..."
for _ in $(seq 1 60); do
  if curl -sf -o /dev/null http://127.0.0.1:5174/; then
    break
  fi
  sleep 1
done

echo "Starting public Cloudflare tunnel..."
: >"$TUNNEL_LOG"
(
  exec npx --yes cloudflared tunnel --url http://127.0.0.1:5174
) >"$TUNNEL_LOG" 2>&1 &
TUNNEL_PID=$!

PUBLIC_URL=""
for _ in $(seq 1 45); do
  PUBLIC_URL="$(grep -Eo 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" | head -n1 || true)"
  if [[ -n "$PUBLIC_URL" ]]; then
    break
  fi
  sleep 1
done

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo ""
echo "Stockd is running on this Pi."
echo "  Local:   http://127.0.0.1:5174"
if [[ -n "${IP:-}" ]]; then
  echo "  LAN:     http://${IP}:5174"
fi
echo "  API:     http://127.0.0.1:8741/api/health"
if [[ -n "$PUBLIC_URL" ]]; then
  echo "  Public:  ${PUBLIC_URL}"
  echo "  Live:    ${PUBLIC_URL}/live"
else
  echo "  Public:  (tunnel URL not ready yet — check $TUNNEL_LOG)"
fi
echo ""
echo "Camera (other terminal):"
echo "  cd hardware/raspberry_pi && source .venv/bin/activate"
echo "  python client.py --api http://127.0.0.1:8741 --camera 0 --wait-motion --confirm"
echo ""
echo "Ctrl+C stops backend + frontend + tunnel."
echo "Note: the Public URL changes every time you restart (quick tunnel)."

wait
