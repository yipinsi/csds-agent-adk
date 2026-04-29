#!/usr/bin/env bash
# run.sh — start all A2A sub-agent servers, then the eval comparison server.
# Usage: ./run.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# ── Detect environment: Docker (system Python) vs local (.venv) ───────────
if [[ -x "$SCRIPT_DIR/.venv/bin/uvicorn" ]]; then
  UVICORN="$SCRIPT_DIR/.venv/bin/uvicorn"
  PYTHON="$SCRIPT_DIR/.venv/bin/python"
elif command -v uvicorn &>/dev/null; then
  UVICORN="uvicorn"
  PYTHON="python"
else
  echo "❌ uvicorn not found. Run: python -m venv .venv && pip install -r requirements.txt"
  exit 1
fi

# ── GCP auth check (skipped in Docker / Cloud Run where ADC is automatic) ─
echo "▶ Checking GCP authentication..."
if ! "$PYTHON" -c "
import google.auth
import google.auth.transport.requests
creds, _ = google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
creds.refresh(google.auth.transport.requests.Request())
print('  ✓ Authenticated as', getattr(creds, 'service_account_email', None) or 'ADC user')
" 2>/dev/null; then
  if command -v gcloud &>/dev/null && [[ -z "${K_SERVICE:-}" ]]; then
    # Local dev: attempt interactive login (only works with a browser)
    echo "  ⚠ GCP credentials expired or missing. Re-authenticating..."
    gcloud auth application-default login --quiet
    echo "  ✓ Re-authenticated."
  else
    # Docker / Cloud Run: no browser, rely on ADC service account
    echo "  ⚠ GCP credentials not found. On Cloud Run this is expected at startup — ADC will be used."
  fi
fi

# ── Ports ──────────────────────────────────────────────────────────────────
POSTSALE_A2A_PORT="${POSTSALE_A2A_PORT:-8081}"       # arch3 postsale sub-agent
PRESALE_A2A_PORT="${PRESALE_A2A_PORT:-8082}"          # arch3 presale sub-agent
PRESALE_A2A_PORT_ARCH4="${PRESALE_A2A_PORT_ARCH4:-8083}"  # arch4 presale sub-agent
EVAL_PORT="${EVAL_PORT:-8080}"

# ── Cleanup on exit ────────────────────────────────────────────────────────
PIDS=()
cleanup() {
  echo ""
  echo "Shutting down sub-agents (PIDs: ${PIDS[*]})..."
  for pid in "${PIDS[@]}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

# ── Start A2A sub-agent servers ────────────────────────────────────────────
echo "▶ Starting arch3 postsale A2A server on :$POSTSALE_A2A_PORT ..."
POSTSALE_A2A_PORT=$POSTSALE_A2A_PORT \
  "$UVICORN" arch3_a2a_planner_entry.postsale_a2a.agent:a2a_app \
  --port "$POSTSALE_A2A_PORT" --log-level warning &
PIDS+=($!)

echo "▶ Starting arch3 presale A2A server on :$PRESALE_A2A_PORT ..."
PRESALE_A2A_PORT=$PRESALE_A2A_PORT \
  "$UVICORN" arch3_a2a_planner_entry.presale_a2a.agent:a2a_app \
  --port "$PRESALE_A2A_PORT" --log-level warning &
PIDS+=($!)

echo "▶ Starting arch4 presale A2A server on :$PRESALE_A2A_PORT_ARCH4 ..."
PRESALE_A2A_PORT_ARCH4=$PRESALE_A2A_PORT_ARCH4 \
  "$UVICORN" arch4_a2a_postsale_entry.presale_a2a.agent:a2a_app \
  --port "$PRESALE_A2A_PORT_ARCH4" --log-level warning &
PIDS+=($!)

# ── Wait for each sub-agent to accept TCP connections ─────────────────────
wait_for_port() {
  local port=$1 name=$2
  echo -n "  Waiting for $name (:$port) ..."
  for _ in $(seq 1 30); do
    if "$PYTHON" -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(('127.0.0.1',$port))==0 else 1)" 2>/dev/null; then
      echo " ✓"
      return 0
    fi
    sleep 1
    echo -n "."
  done
  echo " ✗ timed out — is the sub-agent crashing?"
  exit 1
}

wait_for_port "$POSTSALE_A2A_PORT"      "arch3 postsale A2A"
wait_for_port "$PRESALE_A2A_PORT"       "arch3 presale A2A"
wait_for_port "$PRESALE_A2A_PORT_ARCH4" "arch4 presale A2A"

# ── Start the eval comparison server (foreground) ─────────────────────────
echo ""
echo "✅ All sub-agents ready."
echo "▶ Starting eval server → http://localhost:$EVAL_PORT"
echo ""
exec "$UVICORN" main:app --host 0.0.0.0 --port "$EVAL_PORT" --log-level info
