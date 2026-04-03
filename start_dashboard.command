#!/bin/bash
# TurboQuant OS - Mac Dashboard Launcher
# 仅供 Mac 双击执行

# 强制切入沙盒家目录
cd /Volumes/AI_Drive/AI_SANDBOX/light-llm-os || exit 1

echo "=================================================="
echo "    TurboQuant OS - Engine Ignition Sequence      "
echo "=================================================="

# 激活纯净物理隔离环境
if [ ! -d ".venv" ]; then
    echo "[!] 致命错误：未找到隔离池 .venv"
    sleep 3
    exit 1
fi

source .venv/bin/activate

# 检查端口占用并杀死僵尸
PIDS=$(lsof -ti :8000)
if [ ! -z "$PIDS" ]; then
    echo "[*] 清理旧有桥接占用 (PID: $PIDS)..."
    kill -9 $PIDS
fi

# 在后台驻留拉起 FastAPI 服务
echo "[*] 拉起 m5_api_bridge 核心路由网关..."
python3 scripts/m5_api_bridge.py &
API_PID=$!

# 等待网关建立心跳
sleep 2

# 使用默认浏览器弹出 UI
echo "[*] 正在投射 Web 面板..."
open "file://$(pwd)/web/index.html"

# 将终端保持唤醒以备探针和引擎排气
echo "[!] 系统已起飞。请勿关闭此终端窗口，否则 API 桥接将熔断！"
wait $API_PID
