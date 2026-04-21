#!/bin/bash
# Demo: Python Behavior (Blue) vs. TIGERs Mannheim AI (Yellow)
#
# Requirements:
#   - Sumatra built:           ~/git/ssl/sumatra
#   - ssl-game-controller:     ~/git/ssl/game-controller/ssl-game-controller
#   - Proto files generated:   clients/python/*_pb2.py

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SUMATRA_DIR="$HOME/git/ssl/sumatra"
GC_BIN="$HOME/git/ssl/game-controller/ssl-game-controller"

echo "=== Demo: with TIGERs Behavior ==="
echo ""

PYTHON_VERSION_PATH="$SCRIPT_DIR/.venv/bin/python"
PYTHON_PATH="$SCRIPT_DIR/clients/python"

# 1. Start grSim
echo "[1/4] Start grSim..."
"$SCRIPT_DIR/bin/grSim" &
GRSIM_PID=$!
sleep 2

# 2. Start Sumatra (TIGERs AI for Yellow + integrated GameController on 224.5.23.1:11003)
echo "[2/3] Start Sumatra (TIGERs AI + GameController)..."
cd "$SUMATRA_DIR"
./gradlew :run --args="--moduli simulation_protocol.xml" &
SUMATRA_PID=$!
sleep 5

# 3. Start Python Behavior (Blue)
echo "[3/3] Start Python Behavior (Blue)..."
"$PYTHON_VERSION_PATH" "$PYTHON_PATH/behavior_with_tigers.py" &
BEHAVIOR_PID=$!

echo ""
echo "All processes running."
echo "  grSim:    PID $GRSIM_PID"
echo "  Sumatra:  PID $SUMATRA_PID"
echo "  Behavior: PID $BEHAVIOR_PID"
echo ""
echo "→ Sumatra GUI: Ref → Force Start (or F4)"
echo "End with: Ctrl+C"

trap "kill $GRSIM_PID $SUMATRA_PID $BEHAVIOR_PID 2>/dev/null; echo 'Ended.'" EXIT
wait $BEHAVIOR_PID
