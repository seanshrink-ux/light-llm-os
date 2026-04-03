#!/bin/bash
set -e

WORKSPACE="/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"
ENGINE_DIR="$WORKSPACE/engines/llama.cpp-tq"

# 实验分支获取 (用户要求包含 TurboQuant 支持).
# 暂以 ggerganov 官方仓库为例, 若用户有自定义 Fork 可随时在此替换 url
REPO_URL="https://github.com/ggerganov/llama.cpp.git"
BRANCH="master"

if [ "$1" == "reset" ]; then
    echo ">>> [M2] 执行深度一键重置 (git clean -fdx & make clean)..."
    if [ -d "$ENGINE_DIR" ]; then
        cd "$ENGINE_DIR"
        git clean -fdx
        echo ">>> [M2] 重置清扫完成可以重新触发编译。"
    else
        echo ">>> [M2] 未找到引擎源码无需重置。"
    fi
    exit 0
fi

echo ">>> [M2] 开始安全拉取与编译流程..."
mkdir -p "$WORKSPACE/engines"
cd "$WORKSPACE/engines"

if [ ! -d "llama.cpp-tq" ]; then
    echo ">>> 正在外置硬盘执行浅克隆 (--depth 1) ..."
    git clone --depth 1 -b $BRANCH $REPO_URL llama.cpp-tq
else
    echo ">>> 隔离区实验分支已存在，尝试拉取更新..."
    cd llama.cpp-tq
    git pull origin $BRANCH
    cd ..
fi

cd llama.cpp-tq
echo ">>> [Metal加速/环境隔离] 激活虚拟环境并安装局部 CMake..."
source "$WORKSPACE/.venv/bin/activate"
pip install cmake > /dev/null 2>&1

echo ">>> [Metal加速] 开始 CMake 编译链 (CMAKE_ARGS=\"-DGGML_METAL=ON\")..."
mkdir -p build && cd build
cmake .. -DGGML_METAL=ON -DCMAKE_BUILD_TYPE=Release
cmake --build . --config Release -j $(sysctl -n hw.logicalcpu)

echo ">>> [M2] 编译结束！可执行文件已在 $ENGINE_DIR/build/bin"
