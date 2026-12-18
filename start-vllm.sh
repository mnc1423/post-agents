#!/usr/bin/env bash
set -eu
export HF_HUB_OFFLINE=1
exec conda run --no-capture-output -n qwen-vllm vllm serve "$HOME/models/Qwen3.5-4B-AWQ-4bit" \
  --served-model-name cyankiwi/Qwen3.5-4B-AWQ-4bit \
  --default-chat-template-kwargs '{"enable_thinking":false}' \
  --host 127.0.0.1 --port 1234 --max-model-len 4096 \
  --max-num-seqs 1 --gpu-memory-utilization 0.75 --enforce-eager --language-model-only
