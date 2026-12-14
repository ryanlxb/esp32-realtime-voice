#!/bin/bash
# Fetch sherpa-onnx models from hf-mirror.com (GitHub release downloads stall
# on some networks). Idempotent. Run ON the mini: bash deploy/fetch-models.sh
set -e
cd "$(dirname "$0")/../models" 2>/dev/null || { mkdir -p "$(dirname "$0")/../models"; cd "$(dirname "$0")/../models"; }
M=https://hf-mirror.com
PY=../.venv/bin/python

# --- ASR: SenseVoice-Small int8 (zh/en/ja/ko/yue) ---
D=sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17
mkdir -p "$D"
for f in model.int8.onnx tokens.txt; do
  [ -s "$D/$f" ] || curl -sL --retry 3 -o "$D/$f" "$M/csukuangfj/$D/resolve/main/$f"
done

# --- TTS: melo-vits zh_en (prefer fp32 model.onnx if present) ---
T=vits-melo-tts-zh_en
mkdir -p "$T"
FILES=$(curl -s "$M/api/models/csukuangfj/$T/tree/main?recursive=true" | \
  "$PY" -c "import json,sys; [print(x['path']) for x in json.load(sys.stdin) if x['type']=='file']")
HAS_FP32=$(echo "$FILES" | grep -c "^model.onnx$" || true)
for f in $FILES; do
  case "$f" in README.md|LICENSE|.gitattributes) continue ;; esac
  if [ "$HAS_FP32" = "1" ] && [ "$f" = "model.int8.onnx" ]; then continue; fi
  mkdir -p "$T/$(dirname "$f")"
  [ -s "$T/$f" ] || curl -sL --retry 3 -o "$T/$f" "$M/csukuangfj/$T/resolve/main/$f"
done
ls -la "$D" "$T"
echo MODELS_DONE
