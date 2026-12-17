#!/bin/bash
# «Hey Marco»: more AI-voice examples, then train again.
#   bash wakeword/retrain.sh        (from the marco folder; ~15 min, needs internet)
# Everything it prints is also saved to wakeword/data/run_log.txt
cd "$(dirname "$0")/.." || exit 1
source backend/.venv/bin/activate
mkdir -p wakeword/data
{
  echo "== 1/3 AI хоолой: 600 «Hey Marco» + 600 бусад үг"
  python -u wakeword/synth.py 600
  echo "== 2/3 AI хоолой: 300 төстэй үг («Hey Mar», «Hey Margareta»...)"
  python -u wakeword/synth.py --close 300
  echo "== 3/3 Сургалт"
  python -u wakeword/train.py
  echo "== ДУУСЛАА $(date '+%H:%M')"
} 2>&1 | tee wakeword/data/run_log.txt
