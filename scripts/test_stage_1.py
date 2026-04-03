#!/usr/bin/env python3
import urllib.request
import urllib.error
import json
import time
import os

API_BASE = "http://127.0.0.1:8000/api"
CACHE_ROOT = "/Users/ai_lab/AI/AI_SANDBOX"

def do_request(endpoint, method="GET", data=None):
    url = f"{API_BASE}{endpoint}"
    req = urllib.request.Request(url, method=method)
    if data:
        req.add_header('Content-Type', 'application/json')
        data = json.dumps(data).encode('utf-8')
    try:
        with urllib.request.urlopen(req, data=data) as response:
            return json.loads(response.read().decode('utf-8')), response.status
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode('utf-8')), e.code
    except Exception as e:
        return {"error": str(e)}, 500

def run_tests():
    print("=== [第一战区] 日常调度与防线探测测试开始 ===")
    
    # 状态检查
    resp, status = do_request("/status")
    print(f"[*] API Bridge 存活探测: 状态码={status}, 负载={resp}")
    if status != 200:
        print("[-] API 无法连接，核心桥接服务未运作。")
        return

    # 获取可用模型
    resp, status = do_request("/models")
    if status != 200 or not resp.get("models"):
        print("[-] 无法获取模型列表或冷库中无模型。请检查 API_Bridge 与挂载路径。")
        return
    
    # 使用 Q4 级别模型进行基本调度测试（避免上来就拉满）
    test_model = resp["models"][0]
    for m in resp["models"]:
        if "Q4" in m or "q4" in m:
            test_model = m
            break
            
    print(f"[*] 选定第一阶段测试模型: {test_model}")
    
    # 强制清理热缓存中的模型以触发 Cold Miss
    hot_model_path = os.path.join(CACHE_ROOT, "models", test_model)
    if os.path.exists(hot_model_path):
        print(f"[*] 清理上次遗留的热缓存模型: {hot_model_path}")
        os.remove(hot_model_path)
        
    print("\n--- 阶段 1.1: Cold Miss (冷迁移) VS Hot Hit (热挂载) ---")
    start_payload = {
        "model_name": test_model,
        "local_cache_root": CACHE_ROOT,
        "params": {"n_ctx": 512, "threads": 4},
        "enable_probe": False
    }
    
    print("[*] [Cold Miss] 发起首次启动请求 (将强制从外部 SSD 复制至内部 NVMe)...")
    t0 = time.time()
    resp, status = do_request("/start", method="POST", data=start_payload)
    t1 = time.time()
    cold_miss_time = t1 - t0
    print(f"[+] 首次启动完成: 状态码={status}, 耗时={cold_miss_time:.2f}s")
    if status != 200:
        print(f"[-] 错误明细: {resp}")
        return
    
    print("[*] 发送停止指令以归位...")
    do_request("/stop", method="POST")
    time.sleep(3) # 留时间释放文件句柄
    
    print("[*] [Hot Hit] 发起第二次拉起请求 (同等指纹，强锁 NVMe 原生缓存池启动)...")
    t0 = time.time()
    resp, status = do_request("/start", method="POST", data=start_payload)
    t1 = time.time()
    hot_hit_time = t1 - t0
    print(f"[+] 二次启动完成: 状态码={status}, 耗时={hot_hit_time:.2f}s")
    
    if hot_hit_time < 0.001: hot_hit_time = 0.001
    multiplier = cold_miss_time / hot_hit_time
    print(f"[*] 引擎调度学测量: 热挂载速度是冷挂载的约 {multiplier:.1f} 倍")
    
    print("[*] 发送停止指令...")
    do_request("/stop", method="POST")
    time.sleep(2)
    
    print("\n--- 阶段 1.2: 状态隔离与互斥锁 (Mutex) 测试 ---")
    print("[*] 触发外部虚假构筑任务，悬挂底层维护态互斥锁 (Maintenance Lock)...")
    build_payload = {
        "repo_url": "https://github.com/ggerganov/llama.cpp.git",
        "branch": "master",
        "cmake_flags": "-DTEST=1"
    }
    resp, status = do_request("/maintenance/build", method="POST", data=build_payload)
    print(f"[+] 维护态启动成功: 状态码={status}, 编译器进程 PID={resp.get('pid', 'N/A')}")
    
    time.sleep(1) # 给定充足的锁获取周期
    
    print("[*] 此时模拟外部用户无视状态，强行抛出推理引擎点火指令 (并发撞击测试)...")
    resp, status = do_request("/start", method="POST", data=start_payload)
    if status == 403 and "Locked" in resp.get("detail", ""):
        print("[+] [Mutex 拦截圆满] 越界请求被系统防线无情击碎。")
        print(f"    - 防守原态: HTTP {status} | {resp.get('detail')}")
    else:
        print(f"[-] [Mutex 引爆失败] 锁被绕过，发生严重超控穿越: HTTP {status} | {resp}")
        
    print("\n[*] 测试完成，正发送 [SIGINT] 全局清理所有僵尸桥接端...")
    do_request("/shutdown", method="POST")
    print("=== [第一战区] 兵棋推演结束 ===")

if __name__ == "__main__":
    run_tests()
