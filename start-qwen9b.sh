#!/usr/bin/env bash
set -eu
cd "$HOME/.local/llama-b13435"
export LD_LIBRARY_PATH="$PWD:$PWD/runtime/nvidia/cu13/lib:$HOME/miniconda3/envs/qwen-vllm/lib/python3.13/site-packages/nvidia/cu13/lib:/usr/lib/wsl/lib"
exec ./llama-server -m "$HOME"/.cache/huggingface/hub/models--lmstudio-community--Qwen3.5-9B-GGUF/snapshots/1379f25c6b505a3fc737bd7818cb09389cf807c1/Qwen3.5-9B-Q4_K_M.gguf \
 --host 127.0.0.1 --port 1234 -c 4096 -np 1 -ngl auto --alias Qwen3.5-9B --reasoning off \
 --cors-origins http://127.0.0.1:1234,http://localhost:1234
