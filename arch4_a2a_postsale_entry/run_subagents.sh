#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Arch 4 — start the presale sub-agent A2A server
# The postsale (entry) agent runs in-process via `adk web .`
#
# Usage:
#   ./arch4_a2a_postsale_entry/run_subagents.sh
# ---------------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Load env vars (ports, credentials, etc.)
if [[ -f "$REPO_ROOT/.localenv" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "$REPO_ROOT/.localenv"
  set +a
fi

PRESALE_PORT=${PRESALE_A2A_PORT_ARCH4:-8083}

echo "==> Starting Arch4 PresaleSubAgent on port $PRESALE_PORT"
uvicorn arch4_a2a_postsale_entry.presale_a2a.agent:a2a_app \
  --host localhost \
  --port "$PRESALE_PORT" \
  --reload \
  --app-dir "$REPO_ROOT" &
PRESALE_PID=$!

echo "Presale PID: $PRESALE_PID"
echo ""
echo "Now run in another terminal:"
echo "  adk web ."
echo ""
echo "Press Ctrl+C to stop the presale server."

trap 'echo "Stopping presale server..."; kill $PRESALE_PID 2>/dev/null; wait $PRESALE_PID 2>/dev/null; echo "Done."' INT TERM

wait $PRESALE_PID
