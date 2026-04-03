#!/bin/bash
WORKSPACE="/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"
cd "$WORKSPACE"

MODEL_URL="https://huggingface.co/ggml-org/models/resolve/main/tinyllamas/stories15M-q4_0.gguf"
MODEL_PATH="models/stories15M-q4_0.gguf"

if [ ! -f "$MODEL_PATH" ]; then
    echo ">> [VERIFICATION] 下载微小型测试模型 (15M) 用于验证流转..."
    curl -L -s "$MODEL_URL" -o "$MODEL_PATH"
fi

cat <<EOF > configs/test_config.json
{
    "engine": "llama-cli",
    "model_path": "../models/stories15M-q4_0.gguf",
    "params": {
        "ctx_size": 256,
        "threads": 2,
        "n_predict": 50,
        "prompt": "Once upon a time",
        "mlock": true
    }
}
EOF

echo ">> [VERIFICATION] 启动大控矩阵 M3 Launcher..."
source .venv/bin/activate
OUTPUT=$(python3 scripts/m3_launcher.py --config configs/test_config.json)
echo "$OUTPUT"

PID=$(echo "$OUTPUT" | grep -oE "核心 PID: [0-9]+" | awk '{print $3}')

if [ -n "$PID" ]; then
    echo ">> [VERIFICATION] 捕获到引擎 PID: $PID"
    echo ">> [VERIFICATION] 立即挂载 M4 旁路探针静默监控 (执行 5 秒)..."
    python3 scripts/m4_probe.py --pid "$PID" --interval 0.5 &
    PROBE_PID=$!
    
    # 模拟真实监控运行
    sleep 5
    echo ">> [VERIFICATION] 测试结束，主动引爆断点..."
    kill -9 "$PID" 2>/dev/null || true
    
    # 等待探针处理自身退出逻辑
    wait $PROBE_PID 2>/dev/null || true
    
    LOG_FILE=$(ls -t logs/telemetry_*.jsonl | head -n 1)
    echo ">> [VERIFICATION] 探针流转测试已生成日志: $LOG_FILE"
    echo ">> [VERIFICATION] 机读日志抽样展示: "
    cat "$LOG_FILE" | head -n 2
    cat "$LOG_FILE" | tail -n 1
else
    echo ">> [VERIFICATION] 未能捕获引擎 PID，启动失败。"
fi
