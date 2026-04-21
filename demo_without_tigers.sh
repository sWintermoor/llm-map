#!/bin/bash
# Demo: Python Behavior (Blau) vs. Python Enemy (Gelb)
# with official SSL GameController
#
# Requirements:
#   - ssl-game-controller: ~/git/ssl/game-controller/ssl-game-controller
#   - Proto-Files generate: clients/python/*_pb2.py

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
GC_BIN="$HOME/git/ssl/game-controller/ssl-game-controller"

echo "=== Demo: without TIGERs Behavior ==="
echo ""

PYTHON_VERSION_PATH="$SCRIPT_DIR/.venv/bin/python"
PYTHON_PATH="$SCRIPT_DIR/clients/python"

# 1. Start grSim
echo "[1/3] Start grSim..."
"$SCRIPT_DIR/bin/grSim" &
GRSIM_PID=$!
sleep 2

# 2. Start GameController
echo "[2/3] Start SSL GameController..."
"$GC_BIN" &
GC_PID=$!
sleep 1

# 3. Start Python Behavior (Blue + Yellow)
echo "[3/3] Start Python Behavior..."
"$PYTHON_VERSION_PATH" "$PYTHON_PATH/behavior_without_tigers.py" &
BEHAVIOR_PID=$!

echo ""
echo "All Processes started."
echo "  grSim:          PID $GRSIM_PID"
echo "  GameController: PID $GC_PID"
echo "  Behavior:       PID $BEHAVIOR_PID"
echo ""
echo "GameController UI: http://localhost:8081"
echo "→ COMMANDS → Force Start"
echo ""
echo "End with: Strg+C"

trap "kill $GRSIM_PID $GC_PID $BEHAVIOR_PID 2>/dev/null; echo 'Processes end.'" EXIT
wait $BEHAVIOR_PID
