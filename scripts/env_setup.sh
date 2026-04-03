#!/bin/bash
set -e

WORKSPACE="/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"

echo ">>> [M1] 初始化物理隔离目录树: $WORKSPACE"
mkdir -p "$WORKSPACE/engines"
mkdir -p "$WORKSPACE/models"
mkdir -p "$WORKSPACE/configs"
mkdir -p "$WORKSPACE/logs"
mkdir -p "$WORKSPACE/scripts"

echo ">>> [M1] 创建 Python 隔离虚拟环境 .venv ..."
cd "$WORKSPACE"
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
    echo ">>> .venv 虚拟环境创建成功。"
else
    echo ">>> .venv 虚拟环境已存在跳过。"
fi

# 安装基础探针依赖
source .venv/bin/activate
pip install --upgrade pip > /dev/null 2>&1
pip install psutil > /dev/null 2>&1
echo ">>> [M1] Python 隔离环境 (psutil 探针依赖) 准备就绪。"
echo ">>> [M1] 模块一执行完毕！"
