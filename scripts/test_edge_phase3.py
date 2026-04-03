#!/usr/bin/env python3
import requests
import json
import time
import datetime

API_URL = "http://127.0.0.1:8000/api/start"
STOP_URL = "http://127.0.0.1:8000/api/stop"
PROBE_LOGS_URL = "http://127.0.0.1:8000/api/logs/probe"

# 此目录位于内部极速 NVMe
LOCAL_CACHE_ROOT = "/Users/ai_lab/AI/AI_SANDBOX"

def start_phase_3_c2_death_test():
    print("=== [Phase 3] 深海强锁: C-2 OOM 物理陨落测试 (The Absolute Boundary) ===")
    print(">> ⚠️ 警告: 防护网已撤除！即将触发极其严重的 Major Page Fault！")
    print(">> ⚠️ 警告: 如果您的 Mac 在 5 分钟内彻底失去响应或黑屏重启，这是预期结果。")
    print("=" * 70)
    
    # 确保之前进程清零
    requests.post(STOP_URL)
    time.sleep(1)

    # 发送 Q8_0 的 8.2GB 核弹级权重，并且设定恐怖的 32768 Context Size
    # 以这种绝对无法被 8GB 物理内存容纳的配置，强迫 macOS 走疯狂的 SSD Swap 数据流。
    payload = {
        "model_name": "qwen1_5-7b-chat-q8_0.gguf",
        "local_cache_root": LOCAL_CACHE_ROOT,
        "enable_probe": True,
        "params": {
            "c": 32768,                      # 32K 终极 Context (内存毁灭者)
            "watchdog_mem_percent": 0.0,     # 【撤销安保】: 设置为 0，彻底关闭探针的主动防御与进程斩首机制
            "threads": 8,
            "gpu-layers": 99,                 # 强压 Metal，与 CPU/内存争夺带宽
            "batch-size": 512                
        }
    }

    print(f"[命令] 即将核爆点火，参数下发: {json.dumps(payload['params'])}")
    try:
        resp = requests.post(API_URL, json=payload, timeout=10)
        print(f"[核弹脱离挂架] API Response: {resp.json()}")
    except requests.exceptions.RequestException as e:
        print(f"[错误] Bridge API 无响应 ({e})。系统可能无法处理请求。")
        return

    print("[倒计时结束] 已刺穿降级防线。m4_probe 已变为纯粹观测者的【留缝模式】。")
    print("[监控] 正在强行读取 JSONL 流观察深层内核震荡 (每 1 秒拉取一次)...")
    
    try:
        # 高频拉取，随时准备断接死亡
        for _ in range(600): # 监听长达 10 分钟
            time.sleep(1)
            try:
                log_resp = requests.get(PROBE_LOGS_URL, params={"local_cache_root": LOCAL_CACHE_ROOT}, timeout=2)
                data = log_resp.json().get("data", [])
            except requests.exceptions.ReadTimeout:
                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] 🚨 桥接器超时 (API Bridge Unresponsive)！底层系统极大概率正处于重度挂起状态！")
                continue
            except Exception as e:
                print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] 🚨 获取探针通讯失败: {e}")
                continue
                
            if not data:
                print("等待探针数据反馈...")
                continue
                
            last_entry = data[-1]
                
            meas = last_entry.get("measurements", {})
            if not meas:
                continue
                
            rss = meas.get("process_rss_mb", 0)
            sys_mem = meas.get("sys_mem_percent", 0)
            swap_ins_delta = meas.get("sys_swap_pageins_delta", 0)
            swap_outs_delta = meas.get("sys_swap_pageouts_delta", 0)
            
            # 使用高亮 ANSI 符号警示高 Swap
            alert = ""
            if sys_mem >= 95.0: alert = "🔥 [内核物理防线击穿] "
            if swap_outs_delta > 1000 or swap_ins_delta > 1000: alert += "🌀 [页交换大喷发 Thrashing] "
                
            print(f"[{last_entry.get('timestamp_utc')}] {alert}| RSS吞噬: {rss}MB | 宿主机总内存承载: {sys_mem}% | 页面抢入(Ins): {swap_ins_delta} | 页面挤压(Outs): {swap_outs_delta}")
            
    except KeyboardInterrupt:
        print("\n[紧急抢救] 用户发起了 Ctrl+C！尝试下达停止指令...")
    
    print("[测试终结尝试] 发出 SIGKILL 尝试夺回物理系统控制权...")
    try:
        requests.post(STOP_URL, timeout=5)
        print("停止指令已发送。")
    except:
        print("停止指令发送失败，API已失联，系统需要硬重启。")

if __name__ == "__main__":
    start_phase_3_c2_death_test()
