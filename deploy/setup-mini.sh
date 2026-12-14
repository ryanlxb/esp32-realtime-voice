#!/bin/bash
# One-time setup on Mac mini M4 (16GB): venv + deps + ollama model + sherpa-onnx models.
# Idempotent: re-run to repair. Run ON the mini:  bash deploy/setup-mini.sh
set -x
export PATH=/usr/local/bin:/opt/homebrew/bin:$PATH
export PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
cd "$(dirname "$0")/.." || exit 1
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -U pip -q
.venv/bin/pip install -q aiohttp opuslib numpy scipy sherpa-onnx pytest pytest-asyncio
.venv/bin/python -c "import sherpa_onnx, aiohttp, opuslib; print('deps OK')"
# --- ollama: temporary server for model pull ---
pgrep -x ollama >/dev/null || { nohup ollama serve >/tmp/ollama-serve.log 2>&1 & sleep 4; }
ollama pull qwen2.5:3b-instruct
ollama stop qwen2.5:3b-instruct 2>/dev/null
# --- sherpa-onnx models (ASR: SenseVoice-Small int8; TTS: melo-vits zh_en) ---
bash "$(dirname "$0")/fetch-models.sh"
# clean idle state: LocalStack starts ollama on demand
pkill -f "ollama serve" 2>/dev/null
echo SETUP_DONE
