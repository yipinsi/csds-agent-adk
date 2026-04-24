#!/usr/bin/env bash
# Start both A2A sub-agent servers for arch3.
# Run this before `adk web .` in a separate terminal.
set -e

# Load .localenv if present (mirrors what Python's load_dotenv does)
if [ -f .localenv ]; then
  set -o allexport
  # shellcheck disable=SC1091
  source .localenv
  set +o allexport
fi

PRESALE_PORT=${PRESALE_A2A_PORT:-8082}
POSTSALE_PORT=${POSTSALE_A2A_PORT:-8081}

echo "Starting PresaleSubAgent  → http://localhost:$PRESALE_PORT"
uvicorn arch3_a2a_planner_entry.presale_a2a.agent:a2a_app \
    --host localhost --port "$PRESALE_PORT" --log-level info &
PRESALE_PID=$!

echo "Starting PostsaleSubAgent → http://localhost:$POSTSALE_PORT"
uvicorn arch3_a2a_planner_entry.postsale_a2a.agent:a2a_app \
    --host localhost --port "$POSTSALE_PORT" --log-level info &
POSTSALE_PID=$!

echo ""
echo "Sub-agents running (PIDs: presale=$PRESALE_PID, postsale=$POSTSALE_PID)"
echo "Verify agent cards:"
echo "  http://localhost:$PRESALE_PORT/.well-known/agent-card.json"
echo "  http://localhost:$POSTSALE_PORT/.well-known/agent-card.json"
echo ""
echo "Then start the planner in another terminal:"
echo "  adk web ."
echo ""
echo "Press Ctrl+C to stop all sub-agents."

trap "kill $PRESALE_PID $POSTSALE_PID 2>/dev/null" EXIT
wait
