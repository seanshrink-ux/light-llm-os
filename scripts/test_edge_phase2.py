#!/usr/bin/env python3
import requests
import json
import time

API_URL = "http://127.0.0.1:8000/api/start"
STOP_URL = "http://127.0.0.1:8000/api/stop"
PROBE_LOGS_URL = "http://127.0.0.1:8000/api/logs/probe"

# 此目录位于内部极速 NVMe
LOCAL_CACHE_ROOT = "/Users/ai_lab/AI/AI_SANDBOX"

def start_phase_2():
    print("=== [Phase 2] 防御网首发测试 (Graceful Degradation) ===")
    
    # 确保之前进程清零
    requests.post(STOP_URL)
    time.sleep(1)

    # 发送 Q4_0 的 4.5GB 模型，但是给予暴力的 16384 Context Size
    # 以逼迫 M1 的 8GB Memory+Swap 被完全挂满
    payload = {
        "model_name": "qwen1_5-7b-chat-q4_0.gguf",
        "local_cache_root": LOCAL_CACHE_ROOT,
        "enable_probe": True,
        "params": {
            "c": 16384,                      # 16K Extreme Context
            "watchdog_mem_percent": 92.0,    # 【守护红线】: 物理系统内存达到92%立刻实施斩首回收
            "threads": 8,
            "gpu-layers": 99                 # 强行全载 Metal
        }
    }

    print(f"[命令] 即将发射测试引擎，参数: {json.dumps(payload['params'])}")
    try:
        resp = requests.post(API_URL, json=payload, timeout=5)
        print(f"[引擎热启动] API Response: {resp.json()}")
    except requests.exceptions.RequestException as e:
        print(f"[错误] Bridge API 无响应 ({e})。请确保 m5_api_bridge.py 在后台存活。")
        return

    print("[挂载] 已开始推演流程。现在循环抓取探针的 JSONL 流观测系统心跳监控 (每 2 秒)...")
    try:
        for _ in range(30):
            time.sleep(2)
            log_resp = requests.get(PROBE_LOGS_URL, params={"local_cache_root": LOCAL_CACHE_ROOT})
            data = log_resp.json().get("data", [])
            
            if not data:
                print("等待探针数据收集...")
                continue
                
            last_entry = data[-1]
            if "event" in last_entry:
                print(f"\n[!!!] 探针抛出最终警告状态: {last_entry}")
                if "WATCHDOG_KILL" in last_entry.get("event", ""):
                    print("✅ 测试成功：探针死锁防御已按照设定在内存崩盘前斩除了僵尸进程！")
                break
                
            meas = last_entry.get("measurements", {})
            rss = meas.get("process_rss_mb", 0)
            sys_mem = meas.get("sys_mem_percent", 0)
            swap_outs_delta = meas.get("sys_swap_pageouts_delta", 0)
            print(f"[{last_entry.get('timestamp_utc')}] 存活! | RSS化存: {rss}MB | 宿主机总内存: {sys_mem}% | 页面挤压(Swap Out Delta): {swap_outs_delta}")
            
    except KeyboardInterrupt:
        print("\n[受控中止] 用户按下了 Ctrl+C。发送清理死锁信号...")
    
    print("[测试终结] 执行 Stop 确保残留清除...")
    requests.post(STOP_URL)


if __name__ == "__main__":
    start_phase_2()
