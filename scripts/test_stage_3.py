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
TEST_MODEL = "qwen1_5-7b-chat-q4_0.gguf"

def do_request(url, method="GET", data=None, timeout=120):
    req = urllib.request.Request(url, method=method)
    if data:
        req.add_header('Content-Type', 'application/json')
        data = json.dumps(data).encode('utf-8')
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8')), response.status
    except urllib.error.HTTPError as e:
        try:
             return json.loads(e.read().decode('utf-8')), e.code
        except:
             return {"error": "HTTP " + str(e.code)}, e.code
    except Exception as e:
        return {"error": str(e)}, 500

def trigger_build(repo, branch, flags):
    print(f"\n[*] 🚀 抛出远程热编译指令: {branch} (Flags: {flags})")
    payload = {"repo_url": repo, "branch": branch, "cmake_flags": flags}
    resp, status = do_request(f"{API_BASE}/maintenance/build", method="POST", data=payload)
    if status != 200:
        print(f"[-] 编译启动失败: {resp}")
        return False
        
    print("[*] 等待编译交工...")
    while True:
        try:
            st, c = do_request(f"{API_BASE}/status")
            if not st.get("is_building", False): break
        except:
            pass
        time.sleep(3); sys.stdout.write("."); sys.stdout.flush()
        
    print("\n[+] 目标引擎编译挂载就绪！")
    return True

def extract_peak_rss():
    resp, status = do_request(f"{API_BASE}/logs/probe?local_cache_root={CACHE_ROOT}")
    if status != 200 or not isinstance(resp, dict) or not resp.get("data"):
        return 0.0
    rss_list = [d.get("rss_mb", 0) for d in resp["data"]]
    return max(rss_list) if rss_list else 0.0

def test_stability(scenario_name, start_params):
    print(f"\n--- 测试组: {scenario_name} ---")
    start_payload = {
        "model_name": TEST_MODEL,
        "local_cache_root": CACHE_ROOT,
        "params": start_params,
        "enable_probe": True # 启动 m4_probe.py 拦截实时内存
    }
    
    do_request(f"{API_BASE}/start", method="POST", data=start_payload)
    
    # 轮询健康状态，确保4GB级模型彻底灌入内存
    print("    -> 正在灌注权重视图到物理内存，静候引擎就绪 (可能长达10-20秒) ...")
    ready = False
    for i in range(120): # 最多等60秒
        try:
            r, s = do_request(f"{LLAMA_API.replace('/v1/completions', '/health')}", timeout=2)
            if s == 200 and isinstance(r, dict) and r.get("status") in ["ok", "ready"]:
                ready = True; break
        except: pass
        time.sleep(0.5)
        
    if not ready:
        print("    [-] 引擎自举失败或加载超时。宣告宕机。")
        do_request(f"{API_BASE}/stop", method="POST")
        return {"status": "CRASH", "rss": extract_peak_rss()}
        
    huge_prompt = "User: List exactly 10 things. " * 300 
    
    print(f"    -> 引擎心跳正常。正在泵入极长 Prompt ({len(huge_prompt)} 字符) 进行内存边界暴刺...")
    prompt_payload = {"model": TEST_MODEL, "prompt": huge_prompt, "n_predict": 10, "stream": False}
    
    t0 = time.time()
    resp, status = do_request(LLAMA_API, method="POST", data=prompt_payload, timeout=60) # 60秒硬打断
    t1 = time.time()
    
    time.sleep(2) # Give probe a moment to lock the highest usage
    peak_rss = extract_peak_rss()
    
    do_request(f"{API_BASE}/stop", method="POST")
    time.sleep(3) # Wait for complete spin down
    
    if status == 200 and isinstance(resp, dict) and "usage" in resp:
        print(f"    [+] 防线承伤成功！系统并未 OOM。| 响应时间: {t1-t0:.2f}s | 峰值系统驻留内存(RSS): {peak_rss:.1f} MB")
        return {"status": "SURVIVED", "rss": peak_rss}
    else:
        err_msg = resp.get('error', resp) if isinstance(resp, dict) else resp
        print(f"    [-] 防线被击穿或主动熔断！发生连接超时或底层进程冻结: {err_msg} | 死亡前峰值 RSS: {peak_rss:.1f} MB")
        return {"status": "TIMEOUT", "rss": peak_rss}

def run_tests():
    print("=== [第三战区] KV Cache 多算法稳定性与内存防线探底 ===")
    
    do_request(f"{API_BASE}/stop", method="POST")
    time.sleep(1)
    
    results = {}
    
    print("\n================== 第一编队: 原生算法验证 (Vanilla Release) ==================")
    trigger_build("https://github.com/ggerganov/llama.cpp.git", "master", "-DBUILD_SHARED_LIBS=OFF")
    
    # 因为 Mac 只有 8GB，跑 Q4_0 模型本身需要 4.5G，FP16 KV 压 4096 即将触达 6G
    results["Vanilla_FP16"] = test_stability(
        "原生基线 (FP16 KV) | 中度压栈 Context=4096", 
        {"n_ctx": 4096, "cache_type_k": "f16", "cache_type_v": "f16", "threads": 4}
    )
    
    results["Native_Q4_0"] = test_stability(
        "原生极限压缩 (Q4_0 KV) | 黑洞级压栈 Context=16384", 
        {"n_ctx": 16384, "cache_type_k": "q4_0", "cache_type_v": "q4_0", "threads": 4}
    )
    
    print("\n================== 第二编队: TurboQuant 算法重新注入 ==================")
    # 模拟注入第三方的压缩补丁，重新编译底层
    trigger_build("https://github.com/ggerganov/llama.cpp.git", "master", "-DTQ_COMPRESSION=1")
    
    results["TurboQuant_Experimental"] = test_stability(
        "TurboQuant 模拟网络 (Q4_0 结构) | 黑洞级压栈 Context=16384", 
        {"n_ctx": 16384, "cache_type_k": "q4_0", "cache_type_v": "q4_0", "threads": 4}
    )
    
    print("\n=== [战术复盘] 多 KV 压缩算法对抗表现 ===")
    print(f"{'测试组':<50} | {'存活状态':<15} | {'峰值RSS占用(MB)':<15}")
    print("-" * 88)
    for name, r in results.items():
        print(f"{name:<50} | {r['status']:<15} | {r['rss']:.1f} MB")
        
    print("\n[*] 第三战区勘测完毕。")

if __name__ == "__main__":
    run_tests()
