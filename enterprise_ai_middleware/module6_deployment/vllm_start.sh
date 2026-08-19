#!/bin/bash
# vLLM 部署启动脚本
# 使用方式：bash vllm_start.sh

# 模型路径（微调后的模型）
MODEL_PATH="/models/finetuned-qwen-7b"
# 或使用 HuggingFace 模型名
# MODEL_PATH="unsloth/Qwen2.5-7B-Instruct"

# ---- 启动 vLLM 服务 ----
# 参数说明：
#   --model              模型路径或 HuggingFace 名称
#   --tensor-parallel-size  张量并行数（单卡=1，双卡=2，以此类推）
#   --gpu-memory-utilization  显存利用率（0.9 表示使用 90% 显存）
#   --max-model-len       最大模型长度（影响 KV Cache 显存占用）
#   --quantization        量化方式（awq/gptq/squeezellm，无量化则删除此参数）
#   --port                服务端口
#   --host                监听地址（0.0.0.0 允许外部访问）
#   --dtype               推理精度（auto 自动选择）
#   --enable-prefix-caching  启用前缀缓存，提升多轮对话性能
#   --max-num-seqs        最大并发请求数

python -m vllm.entrypoints.openai.api_server \
    --model "${MODEL_PATH}" \
    --tensor-parallel-size 1 \
    --gpu-memory-utilization 0.9 \
    --max-model-len 8192 \
    --quantization awq \
    --port 8001 \
    --host 0.0.0.0 \
    --dtype auto \
    --enable-prefix-caching \
    --max-num-seqs 32 \
    --trust-remote-code


# =============================================
# 备选方案：CPU 推理（无 GPU 环境）
# =============================================
# python -m vllm.entrypoints.openai.api_server \
#     --model "${MODEL_PATH}" \
#     --port 8001 \
#     --host 0.0.0.0 \
#     --max-model-len 2048 \
#     --dtype float32 \
#     --cpu-offload-gb 16 \
#     --trust-remote-code


# =============================================
# 备选方案：多卡推理（Tensor Parallel）
# =============================================
# python -m vllm.entrypoints.openai.api_server \
#     --model "${MODEL_PATH}" \
#     --tensor-parallel-size 4 \
#     --gpu-memory-utilization 0.85 \
#     --max-model-len 8192 \
#     --port 8001 \
#     --host 0.0.0.0 \
#     --trust-remote-code