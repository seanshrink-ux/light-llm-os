#!/usr/bin/env python3
import os
import sys
import glob
import subprocess
import signal
import time
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

WORKSPACE = "/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"
ENGINES_DIR = os.path.join(WORKSPACE, "engines/llama.cpp-tq/build/bin")
MODELS_DIR = os.path.join(WORKSPACE, "models")
# The external logs are kept as a secondary fallback
LOGS_DIR = os.path.join(WORKSPACE, "logs")

app = FastAPI(title="TurboQuant API Bridge")

# 放开沙盒的跨域防御，保证原生单页 HTML (`file:///`) 直连
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class StartRequest(BaseModel):
    model_name: str
    local_cache_root: str
    params: dict
    enable_probe: bool = False

class BuildRequest(BaseModel):
    repo_url: str
    branch: str
    cmake_flags: str = ""

# 全局内存级状态池 (轻快小)
state = {
    "engine_process": None,
    "probe_process": None,
    "engine_log_file": None,
    "maintenance_lock": False,
    "builder_process": None,
    "builder_log_file": None
}

@app.get("/api/models")
def list_models():
    """获取外置沙盒主仓库（冷数据区）内的所有 GGUF 权重"""
    files = glob.glob(os.path.join(MODELS_DIR, "*.gguf"))
    models = [os.path.basename(f) for f in files]
    return {"models": models}

@app.get("/api/status")
def get_status():
    """探测核心引擎存活状况与端口就绪度"""
    is_running = state["engine_process"] is not None and state["engine_process"].poll() is None
    is_building = state["builder_process"] is not None and state["builder_process"].poll() is None
    if not is_building and state["maintenance_lock"]:
        state["maintenance_lock"] = False # Unlock if dead
        
    return {
        "is_running": is_running,
        "is_building": state["maintenance_lock"],
        "pid": state["engine_process"].pid if is_running else None
    }

@app.post("/api/start")
def start_engine(req: StartRequest):
    if state["maintenance_lock"]:
        raise HTTPException(status_code=403, detail="System Locked: In Maintenance Built state.")
    if state["engine_process"] and state["engine_process"].poll() is None:
        raise HTTPException(status_code=400, detail="引擎仍在运行，请先停止。")
        
    import shutil
    cache_root = req.local_cache_root
    if not cache_root:
        raise HTTPException(status_code=400, detail="未指定本地高速热缓存目录 (Local Cache Root)。")
        
    cache_bin = os.path.join(cache_root, "bin")
    cache_models = os.path.join(cache_root, "models")
    cache_logs = os.path.join(cache_root, "logs")
    
    for d in [cache_bin, cache_models, cache_logs]:
        os.makedirs(d, exist_ok=True)
        
    ext_engine = os.path.join(ENGINES_DIR, "llama-server")
    hot_engine = os.path.join(cache_bin, "llama-server")
    
    if not os.path.exists(ext_engine):
        raise HTTPException(status_code=500, detail="未找到外部持久化引擎可执行包 [模块二编译可能已丢失]。")
        
    if not os.path.exists(hot_engine) or os.path.getsize(ext_engine) != os.path.getsize(hot_engine):
        print(f"[Hot Deploy] Syncing engine to {hot_engine}...")
        shutil.copy2(ext_engine, hot_engine)
        os.chmod(hot_engine, 0o755)
        
    ext_model = os.path.join(MODELS_DIR, req.model_name)
    hot_model = os.path.join(cache_models, req.model_name)
    
    if not os.path.exists(ext_model):
        raise HTTPException(status_code=400, detail=f"外接持久化仓库缺失该模型: {ext_model}")
        
    if not os.path.exists(hot_model) or os.path.getsize(ext_model) != os.path.getsize(hot_model):
        print(f"[Hot Deploy] Syncing heavy model to {hot_model} (NVMe IO bypass transfer in progress)...")
        shutil.copy2(ext_model, hot_model)

    # 硬件红线底层强制拦截 (MLOCK 封禁池)
    restricted = {"mlock", "ml", "eviction_policy", "keep_n", "watchdog_mem_percent"}
    
    ev_policy = req.params.get("eviction_policy", "fifo")
    keep_n = req.params.get("keep_n", 0)
    
    # 强制固定 OpenAI API 仿真监听地址 (已重定向到热缓存)
    cmd = [hot_engine, "-m", hot_model, "--host", "127.0.0.1", "--port", "8080"]
    
    if ev_policy == "anchor":
        cmd.extend(["--keep", str(keep_n)])
    elif ev_policy == "strict":
        cmd.extend(["--keep", "-1"])
    for k, v in req.params.items():
        if k in restricted:
            print(f"[安保网络] 已强行剥离物理内存锁定钩子 '{k}' 为了 macOS 触发 Swap 自保。")
            continue
        arg = f"--{k.replace('_', '-')}" if len(k) > 1 else f"-{k}"
        if isinstance(v, bool):
            if v: cmd.append(arg)
        elif str(v).strip() != "":
            cmd.extend([arg, str(v)])

    # 重定向日志以便前卫 Web 面板抽取流 (保存至热缓存 NVMe 防丢)
    log_fd = open(os.path.join(cache_logs, "engine_current.log"), "w")
    state["engine_log_file"] = log_fd
    
    print(f">> [Bridge] 🚀 高速牵引拉起: {' '.join(cmd)}")
    p_engine = subprocess.Popen(cmd, stdout=log_fd, stderr=subprocess.STDOUT)
    state["engine_process"] = p_engine

    # 根据配置隔离化拨起 OOM 探针针脚 (写入热缓存)
    if req.enable_probe:
        print(f">> [Bridge] 🚀 正在往 PID: {p_engine.pid} 植入 m4_probe 旁路探针")
        watchdog = str(req.params.get("watchdog_mem_percent", 88.0))
        probe_cmd = ["python3", os.path.join(WORKSPACE, "scripts/m4_probe.py"), "--pid", str(p_engine.pid), "--interval", "1.0", "--log-dir", cache_logs, "--max-mem-percent", watchdog]
        p_probe = subprocess.Popen(probe_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        state["probe_process"] = p_probe

    return {"status": "success", "pid": p_engine.pid, "api_endpoint": "http://127.0.0.1:8080/v1"}


@app.post("/api/stop")
def stop_engine():
    if state["engine_process"]:
        if state["engine_process"].poll() is None:
            # Unix-like 物理暴切
            os.kill(state["engine_process"].pid, signal.SIGKILL)
        state["engine_process"] = None
        if state["engine_log_file"]:
            state["engine_log_file"].close()
            state["engine_log_file"] = None
    return {"status": "stopped"}

@app.post("/api/shutdown")
def shutdown_system():
    """彻底撕毁整个运行桥接及子进程"""
    if state["engine_process"] and state["engine_process"].poll() is None:
        os.kill(state["engine_process"].pid, signal.SIGKILL)
    if state["builder_process"] and state["builder_process"].poll() is None:
        os.kill(state["builder_process"].pid, signal.SIGKILL)
    
    print(">> [Bridge] 🔌 接收到前端全局关闭指令，所有子进程已掐断，物理桥接正在自毁...")
    # 发送中断信号给自身，引发 FastAPI 规范优雅退出
    os.kill(os.getpid(), signal.SIGINT)
    return {"status": "shutting_down"}


@app.get("/api/logs/engine")
def get_engine_logs(local_cache_root: str = ""):
    """倒序抽取原生 C++ 句柄排气尾端信息"""
    log_path = os.path.join(local_cache_root, "logs", "engine_current.log") if local_cache_root else os.path.join(LOGS_DIR, "engine_current.log")
    if not os.path.exists(log_path):
        return {"logs": ""}
    try:
        out = subprocess.check_output(["tail", "-n", "80", log_path])
        return {"logs": out.decode("utf-8", errors="replace")}
    except Exception as e:
        return {"logs": f"错误日志提取碰壳: {str(e)}"}

@app.get("/api/logs/probe")
def get_probe_logs(local_cache_root: str = ""):
    """透传高度浓缩纯化后的 RAM/JSONL 开销流谱"""
    if not state["engine_process"]:
        return {"data": []}
    pid = state["engine_process"].pid
    
    target_logs_dir = os.path.join(local_cache_root, "logs") if local_cache_root else LOGS_DIR
    files = glob.glob(os.path.join(target_logs_dir, f"telemetry_{pid}_*.jsonl"))
    if not files:
        return {"data": []}
        
    latest_file = max(files, key=os.path.getmtime)
    try:
        out = subprocess.check_output(["tail", "-n", "20", latest_file])
        lines = out.decode("utf-8").strip().split('\n')
        parsed = [json.loads(line) for line in lines if line.strip().startswith('{')]
        return {"data": parsed}
    except Exception as e:
        return {"data": []}

@app.post("/api/maintenance/build")
def build_engine(req: BuildRequest):
    if state["engine_process"] and state["engine_process"].poll() is None:
        raise HTTPException(status_code=403, detail="Inference is running. Stop Engine first.")
    if state["maintenance_lock"]:
        raise HTTPException(status_code=400, detail="Builder is already running.")
        
    state["maintenance_lock"] = True
    log_fd = open(os.path.join(LOGS_DIR, "builder_current.log"), "w")
    state["builder_log_file"] = log_fd
    
    flags = [f.strip() for f in req.cmake_flags.split(",") if f.strip()]
    cmd = ["python3", os.path.join(WORKSPACE, "scripts/m6_builder.py"), req.repo_url, req.branch] + flags
    
    print(f">> [Bridge] 🧱 起吊前置编译器: {' '.join(cmd)}")
    p_builder = subprocess.Popen(cmd, stdout=log_fd, stderr=subprocess.STDOUT)
    state["builder_process"] = p_builder
    
    return {"status": "success", "pid": p_builder.pid}

@app.get("/api/logs/builder")
def get_builder_logs():
    """抽取 Build 编译器日志"""
    log_path = os.path.join(LOGS_DIR, "builder_current.log")
    if not os.path.exists(log_path):
        return {"logs": "No build process started."}
    try:
        out = subprocess.check_output(["tail", "-n", "80", log_path])
        return {"logs": out.decode("utf-8", errors="replace")}
    except Exception as e:
        return {"logs": f"Error: {str(e)}"}

if __name__ == "__main__":
    print(">> [API Bridge] TurboQuant 零负担内网管控桥建立在 8000 端口...")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
