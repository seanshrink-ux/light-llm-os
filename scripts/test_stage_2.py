#!/usr/bin/env python3
import urllib.request
import urllib.error
import json
import time
import os
import sys

API_BASE = "http://127.0.0.1:8000/api"
LLAMA_API = "http://127.0.0.1:8080/v1/completions"
CACHE_ROOT = "/Users/ai_lab/AI/AI_SANDBOX"

def do_request(url, method="GET", data=None):
    req = urllib.request.Request(url, method=method)
    if data:
        req.add_header('Content-Type', 'application/json')
        data = json.dumps(data).encode('utf-8')
    try:
        with urllib.request.urlopen(req, data=data) as response:
            return json.loads(response.read().decode('utf-8')), response.status
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode('utf-8')), e.code
        except:
             return {"error": "HTTP " + str(e.code)}, e.code
    except Exception as e:
        return {"error": str(e)}, 500

def trigger_build(repo, branch, flags):
    print(f"[*] 🚀 抛出远程热编译指令: {branch} (Flags: {flags})")
    payload = {
        "repo_url": repo,
        "branch": branch,
        "cmake_flags": flags
    }
    resp, status = do_request(f"{API_BASE}/maintenance/build", method="POST", data=payload)
    if status != 200:
        print(f"[-] 编译启动失败: {resp}")
        return False
        
    print("[*] 正在等待编译阵列交工 (通常耗时 30-60 秒)...")
    while True:
        st, c = do_request(f"{API_BASE}/status")
        if not st.get("is_building", False):
            break
        time.sleep(3)
        sys.stdout.write(".")
        sys.stdout.flush()
        
    print("\n[+] 目标引擎编译挂载就绪！")
    return True

def test_model_performance(model_name):
    print(f"    -> 挂载模型: {model_name}")
    start_payload = {
        "model_name": model_name,
        "local_cache_root": CACHE_ROOT,
        "params": {"n_predict": 64},
        "enable_probe": False
    }
    
    do_request(f"{API_BASE}/start", method="POST", data=start_payload)
    
    # 轮询 8080 端口存活
    ready = False
    for i in range(20):
        try:
            r, s = do_request(f"{LLAMA_API.replace('/v1/completions', '/health')}")
            if s == 200: ready = True; break
        except: pass
        time.sleep(0.5)
        
    if not ready:
        time.sleep(2) # 强行缓冲
        
    print(f"    -> 开始泵入推理请求...")
    prompt_payload = {
        "model": model_name,
        "prompt": "The future of AI is",
        "n_predict": 30,
        "stream": False # llama.cpp v1 api returns usage data
    }
    
    t0 = time.time()
    resp, status = do_request(LLAMA_API, method="POST", data=prompt_payload)
    t1 = time.time()
    
    do_request(f"{API_BASE}/stop", method="POST")
    time.sleep(1)
    
    if status == 200 and "usage" in resp:
        ttft = t1 - t0 # Approximation for non-streaming
        tps = resp['usage']['completion_tokens'] / ttft if ttft > 0 else 0
        print(f"    [+] 测试完毕 | 总耗时: {ttft:.2f}s | 解码率: ~{tps:.1f} TPS")
        return {"ttft": ttft, "tps": tps}
    else:
        print(f"    [-] 推理测试由于系统负载或API错误而失败: {resp}")
        return None

def run_tests():
    print("=== [第二战区] A/B 基准矩阵对抗测试与动态算法引擎重编译 ===")
    
    do_request(f"{API_BASE}/stop", method="POST") # 清理遗留
    
    models = ["stories15M-q4_0.gguf", "qwen1_5-7b-chat-q4_0.gguf"]
    results = {}
    
    # 模拟 Vanilla 基线
    print("\n--- 实验组 A: Vanilla 基线算法 (Master Branch, Standard Flags) ---")
    trigger_build("https://github.com/ggerganov/llama.cpp.git", "master", "-DBUILD_SHARED_LIBS=OFF")
    
    results["Vanilla"] = {}
    for mod in models:
        results["Vanilla"][mod] = test_model_performance(mod)
        
    # 模拟 TurboQuant 优化分支 (此处利用特定的 CMake Flag 传参来验证 Builder 能动态重编译并生效)
    print("\n--- 实验组 B: TurboQuant 压缩算法模拟 (Master Branch, TQ-Optimization Flags) ---")
    trigger_build("https://github.com/ggerganov/llama.cpp.git", "master", "-DGGML_DISABLE_NUMA=1,-DTQ_EXPERIMENT=1")
    
    results["TurboQuant"] = {}
    for mod in models:
        results["TurboQuant"][mod] = test_model_performance(mod)
        
    print("\n=== [战术复盘] 四象限 A/B 对抗矩阵结果 ===")
    print(f"{'组合模式':<40} | {'响应速度(TTFT)':<15} | {'吞吐能力(TPS)':<15}")
    print("-" * 75)
    for algo in ["Vanilla", "TurboQuant"]:
        for mod in models:
            r = results[algo][mod]
            m_short = mod.replace("-chat-q4_0.gguf", "").replace("-q4_0.gguf", "")
            combo = f"[{algo}] x [{m_short}]"
            if r:
                print(f"{combo:<40} | {r['ttft']:.2f}s{'':<10} | {r['tps']:.1f} tokens/s")
            else:
                print(f"{combo:<40} | FAILED{'':<9} | FAILED")

    print("\n[*] 引擎核心已归位。测试结束。")

if __name__ == "__main__":
    run_tests()
