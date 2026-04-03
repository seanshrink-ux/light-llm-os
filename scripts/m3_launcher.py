#!/usr/bin/env python3
import json
import subprocess
import argparse
import sys
import os

WORKSPACE = "/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"
ENGINES_DIR = os.path.join(WORKSPACE, "engines/llama.cpp-tq/build/bin")

def main():
    parser = argparse.ArgumentParser(description="TurboQuant M3 Launcher")
    parser.add_argument("--config", type=str, required=True, help="Path to JSON config file")
    args = parser.parse_args()

    config_path = os.path.abspath(args.config)
    with open(config_path, 'r') as f:
        config = json.load(f)

    engine_name = config.get("engine", "llama-cli")
    engine_path = os.path.join(ENGINES_DIR, engine_name)
    
    if not os.path.exists(engine_path):
        print(f"[Launcher] 错误: 未找到引擎可执行文件 {engine_path}")
        sys.exit(1)

    cmd = [engine_path]
    cmd.extend(["-m", config.get("model_path", "")])
    
    params = config.get("params", {})
    
    # 动态拼接参数并拦截红线危险参数
    restricted_args = {"mlock", "ml"}
    
    for key, val in params.items():
        if key in restricted_args:
            print(f"[Launcher] 警告: 配置文件内包含被禁止的锁存参数 '{key}'。为了保证 macOS 触发自然 Swap，该参数已被安保中心拦截丢弃。")
            continue
            
        arg_key = f"--{key.replace('_', '-')}" if len(key) > 1 else f"-{key}"
        
        if isinstance(val, bool):
            if val:
                cmd.append(arg_key)
        else:
            cmd.append(arg_key)
            cmd.append(str(val))

    print(f"[Launcher] 准备启动进程: {' '.join(cmd)}")
    
    # 非阻塞启动
    process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"\n[Launcher] 🚀 引擎已启动! 核心 PID: {process.pid}")
    print(f"[Launcher] 请将此 PID 丢给 m4_probe.py 进行性能遥测。")
    print(f"探针命令示例: source {WORKSPACE}/.venv/bin/activate && python3 {WORKSPACE}/scripts/m4_probe.py --pid {process.pid}")

if __name__ == "__main__":
    main()
