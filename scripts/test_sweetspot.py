#!/usr/bin/env python3
"""
TurboQuant-OS Sweet Spot Matrix Tester
自动遍历 模型×KV算法×Context 的配置矩阵，采集稳定性/质量/速度指标。
性能优先级: 稳定性 > 生成质量 > 生成速度
"""
import urllib.request
import urllib.error
import json
import time
import os
import sys
import datetime

API_BASE = "http://127.0.0.1:8000/api"
LLAMA_API = "http://127.0.0.1:8080/v1"
CACHE_ROOT = "/Users/ai_lab/AI/AI_SANDBOX"
RESULTS_DIR = "/Volumes/AI_Drive/AI_SANDBOX/light-llm-os/logs"
COOLDOWN_SECONDS = 15  # 测试点之间的冷却时间

# 标准化测试 Prompt（用于速度和稳定性测量）
STABILITY_PROMPT = "Please explain the concept of quantum entanglement in simple terms, covering: 1) what it is, 2) how it was discovered, 3) its practical applications. Be thorough and detailed."

# 质量验证 Prompt（批次 Delta）
QUALITY_PROMPTS = {
    "T-QA": {
        "prompt": "用中文简要解释量子纠缠。要求：准确、简洁、不超过200字。",
        "judge": "factual_accuracy"
    },
    "T-MATH": {
        "prompt": "一个水池有两根进水管和一根排水管。单独开第一根进水管6小时可以注满,单独开第二根进水管8小时可以注满,单独开排水管12小时可以排空。如果三根管同时打开,多少小时可以注满水池?请给出详细的解题过程。",
        "judge": "math_correctness",  # 正确答案: 8小时
        "answer": 8
    },
    "T-CODE": {
        "prompt": "Write a Python class implementing an LRU Cache with get(key), put(key, value), and a max capacity. Include type hints and a brief test.",
        "judge": "code_correctness"
    },
    "T-LONG": {
        "prompt": "Please read the following technical document carefully and list ALL risk factors mentioned:\n\n" + open("/Volumes/AI_Drive/AI_SANDBOX/light-llm-os/RISK_ASSESSMENT_MEMO.md").read() + "\n\nList every risk factor as a numbered bullet point.",
        "judge": "extraction_completeness"
    }
}


def api_call(url, method="GET", data=None, timeout=120):
    """统一 HTTP 调用封装"""
    req = urllib.request.Request(url, method=method)
    body = None
    if data:
        req.add_header('Content-Type', 'application/json')
        body = json.dumps(data).encode('utf-8')
    try:
        with urllib.request.urlopen(req, body, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8')), resp.status
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode('utf-8')), e.code
        except:
            return {"error": f"HTTP {e.code}"}, e.code
    except Exception as e:
        return {"error": str(e)}, 500


def wait_engine_ready(max_wait=120):
    """轮询引擎健康状态"""
    for i in range(max_wait * 2):
        try:
            r, s = api_call(f"{LLAMA_API.replace('/v1', '')}/health", timeout=2)
            if s == 200 and isinstance(r, dict) and r.get("status") in ["ok", "ready", "no slot available"]:
                return True
        except:
            pass
        time.sleep(0.5)
    return False


def get_probe_snapshot():
    """获取探针最新遥测快照"""
    try:
        r, s = api_call(f"{API_BASE}/logs/probe?local_cache_root={CACHE_ROOT}")
        if s == 200 and r.get("data"):
            entries = r["data"]
            # 提取峰值
            peak_rss = max((e.get("measurements", {}).get("process_rss_mb", 0) for e in entries), default=0)
            peak_sys = max((e.get("measurements", {}).get("sys_mem_percent", 0) for e in entries), default=0)
            total_pageins = sum(e.get("measurements", {}).get("sys_swap_pageins_delta", 0) for e in entries)
            total_pageouts = sum(e.get("measurements", {}).get("sys_swap_pageouts_delta", 0) for e in entries)
            # 检查看门狗事件
            watchdog_killed = False
            kill_reason = ""
            for e in entries:
                if e.get("event") == "WATCHDOG_KILL":
                    watchdog_killed = True
                    kill_reason = e.get("reason", "")
                    # 从原因字符串中提取百分比
                    try:
                        import re
                        m = re.search(r"at ([\d.]+)%", kill_reason)
                        if m: peak_sys = max(peak_sys, float(m.group(1)))
                    except: pass
            
            return {
                "peak_rss_mb": peak_rss,
                "peak_sys_mem_pct": peak_sys,
                "total_swap_pageins": total_pageins,
                "total_swap_pageouts": total_pageouts,
                "watchdog_killed": watchdog_killed,
                "kill_reason": kill_reason
            }
    except:
        pass
    return {"peak_rss_mb": 0, "peak_sys_mem_pct": 0, "total_swap_pageins": 0, "total_swap_pageouts": 0, "watchdog_killed": False}


def run_single_test(test_id, model_name, kv_params, n_ctx, extra_params=None):
    """执行单个测试点"""
    print(f"\n{'='*70}")
    print(f"[{test_id}] 模型={model_name} | KV={kv_params} | n_ctx={n_ctx}")
    print(f"{'='*70}")

    # 确保清场并尝试净化内存
    api_call(f"{API_BASE}/stop", method="POST")
    print(f"  -> 净化系统内存 (Purgeable memory)...")
    os.system("memory_pressure -S -l warn >/dev/null 2>&1") 
    time.sleep(3)

    params = {
        "c": n_ctx,
        "threads": 4,
        "gpu-layers": 99,
        "batch-size": 512,
        "watchdog_mem_percent": 88.0,
    }
    # 合并 KV 参数
    params.update(kv_params)
    if extra_params:
        params.update(extra_params)

    payload = {
        "model_name": model_name,
        "local_cache_root": CACHE_ROOT,
        "enable_probe": True,
        "params": params
    }

    result = {
        "test_id": test_id,
        "model": model_name,
        "kv_config": kv_params,
        "n_ctx": n_ctx,
        "timestamp": datetime.datetime.now().isoformat(),
        # P0: 稳定性
        "alive": False,
        "watchdog_killed": False,
        "peak_rss_mb": 0,
        "peak_sys_mem_pct": 0,
        "swap_pageins": 0,
        "swap_pageouts": 0,
        # P1: 质量
        "output_complete": False,
        "output_text": "",
        # P2: 速度
        "load_time_s": 0,
        "ttft_s": 0,
        "tokens_per_sec": 0,
        "total_tokens": 0,
    }

    # 启动引擎
    t_start = time.time()
    print(f"  -> 启动引擎中...")
    resp, status = api_call(f"{API_BASE}/start", method="POST", data=payload)
    if status != 200:
        print(f"  ❌ 启动失败: {resp}")
        result["verdict"] = "START_FAILED"
        return result

    # 等待就绪
    print(f"  -> 等待模型加载 (最长 120s)...")
    ready = wait_engine_ready(120)
    t_ready = time.time()
    result["load_time_s"] = round(t_ready - t_start, 2)

    if not ready:
        probe = get_probe_snapshot()
        result.update(probe)
        result["verdict"] = "WATCHDOG_KILL" if probe["watchdog_killed"] else "LOAD_TIMEOUT"
        print(f"  ❌ 引擎加载失败 | 判定: {result['verdict']} | 峰值内存: {probe['peak_sys_mem_pct']}%")
        api_call(f"{API_BASE}/stop", method="POST")
        return result

    result["alive"] = True
    print(f"  ✅ 引擎就绪 (加载耗时: {result['load_time_s']}s)")

    # 发送推理请求
    print(f"  -> 发送推理请求...")
    infer_payload = {
        "model": model_name,
        "prompt": STABILITY_PROMPT,
        "n_predict": 256,
        "stream": False,
        "temperature": 0.7
    }
    t_infer = time.time()
    resp, status = api_call(f"{LLAMA_API}/completions", method="POST", data=infer_payload, timeout=120)
    t_done = time.time()
    result["ttft_s"] = round(t_done - t_infer, 2)

    # 采集探针数据
    time.sleep(2)
    probe = get_probe_snapshot()
    result.update({
        "peak_rss_mb": probe["peak_rss_mb"],
        "peak_sys_mem_pct": probe["peak_sys_mem_pct"],
        "swap_pageins": probe["total_swap_pageins"],
        "swap_pageouts": probe["total_swap_pageouts"],
        "watchdog_killed": probe["watchdog_killed"],
    })

    if status == 200 and isinstance(resp, dict):
        choices = resp.get("choices", [{}])
        text = choices[0].get("text", "") if choices else ""
        usage = resp.get("usage", {})
        completion_tokens = usage.get("completion_tokens", 0)
        result["output_text"] = text[:500]  # 截取前500字符
        result["output_complete"] = resp.get("choices", [{}])[0].get("finish_reason") == "stop" if choices else False
        result["total_tokens"] = completion_tokens
        if t_done - t_infer > 0 and completion_tokens > 0:
            result["tokens_per_sec"] = round(completion_tokens / (t_done - t_infer), 2)
        result["verdict"] = "PASS"
        print(f"  ✅ 推理完成 | {completion_tokens} tokens | {result['tokens_per_sec']} tok/s | RSS: {probe['peak_rss_mb']}MB | 系统内存: {probe['peak_sys_mem_pct']}%")
    else:
        result["verdict"] = "WATCHDOG_KILL" if probe["watchdog_killed"] else "INFERENCE_TIMEOUT"
        print(f"  ❌ 推理失败 | 判定: {result['verdict']} | RSS: {probe['peak_rss_mb']}MB | 系统内存: {probe['peak_sys_mem_pct']}%")

    # 清场
    api_call(f"{API_BASE}/stop", method="POST")
    print(f"  -> 冷却 {COOLDOWN_SECONDS}s...")
    time.sleep(COOLDOWN_SECONDS)

    return result


def determine_stability_grade(r):
    """根据优先级判定综合评级"""
    if not r["alive"] or r["watchdog_killed"]:
        return "☠️ DEAD"
    if r["peak_sys_mem_pct"] >= 85:
        return "🔥 CRITICAL"
    if r["swap_pageouts"] > 10000:
        return "🟠 HEAVY_SWAP"
    if r["swap_pageouts"] > 100:
        return "🟡 LIGHT_SWAP"
    return "🟢 SMOOTH"


def run_batch(batch_name, test_points):
    """执行一个批次的所有测试点"""
    print(f"\n{'#'*70}")
    print(f"# 批次 {batch_name} 启动")
    print(f"{'#'*70}")

    results = []
    for tp in test_points:
        r = run_single_test(**tp)
        r["stability_grade"] = determine_stability_grade(r)
        results.append(r)

        # 写入 JSONL 结果文件（每条即时写入）
        result_file = os.path.join(RESULTS_DIR, f"sweetspot_{batch_name}.jsonl")
        with open(result_file, "a") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    # 打印批次汇总
    print(f"\n{'='*70}")
    print(f"批次 {batch_name} 完成 — 结果汇总")
    print(f"{'='*70}")
    print(f"{'测试点':<8} | {'模型':<35} | {'KV':<10} | {'n_ctx':<7} | {'评级':<15} | {'tok/s':<8} | {'峰值内存%':<8}")
    print("-" * 105)
    for r in results:
        kv_str = list(r["kv_config"].values())[0] if r["kv_config"] else "default"
        print(f"{r['test_id']:<8} | {r['model']:<35} | {kv_str:<10} | {r['n_ctx']:<7} | {r['stability_grade']:<15} | {r['tokens_per_sec']:<8} | {r['peak_sys_mem_pct']:<8}")

    return results


def run_quality_tests(model_name, kv_params, n_ctx, extra_params=None):
    """
    批次 Delta: 对识别出的甜点进行质量全检
    """
    print(f"\n{'#'*70}")
    print(f"# 批次 Delta: 质量全检模式 启动")
    print(f"# 目标: {model_name} | KV={kv_params} | n_ctx={n_ctx}")
    print(f"{'#'*70}")

    # 1. 确保引擎启动
    payload = {
        "model_name": model_name,
        "local_cache_root": CACHE_ROOT,
        "enable_probe": True,
        "params": {
            "c": n_ctx, "threads": 4, "gpu-layers": 99, 
            "batch-size": 512, "watchdog_mem_percent": 88.0
        }
    }
    payload["params"].update(kv_params)
    if extra_params: payload["params"].update(extra_params)

    api_call(f"{API_BASE}/stop", method="POST")
    time.sleep(2)
    os.system("memory_pressure -S -l warn >/dev/null 2>&1")
    
    print(f"  -> 点火准备 (Warmup)...")
    resp, status = api_call(f"{API_BASE}/start", method="POST", data=payload)
    if not wait_engine_ready(120):
        print("  ❌ 引擎预热失败，取消质量测试。")
        return []

    results = []
    output_log = os.path.join(RESULTS_DIR, f"quality_delta_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
    
    with open(output_log, "w") as f_log:
        f_log.write(f"TurboQuant-OS Quality Delta Report\nTarget: {model_name}\nConfig: {kv_params}\n\n")

        for task_id, task in QUALITY_PROMPTS.items():
            print(f"\n  [执行 {task_id}] {task.get('prompt')[:40]}...")
            infer_payload = {
                "model": model_name,
                "prompt": task["prompt"],
                "n_predict": 1024,
                "temperature": 0.0, # 固定温度以保证可复现性
                "stream": False
            }
            t_start = time.time()
            resp, status = api_call(f"{LLAMA_API}/completions", method="POST", data=infer_payload, timeout=120)
            t_end = time.time()
            
            out_text = ""
            if status == 200:
                out_text = resp["choices"][0]["text"]
                print(f"  ✅ 完成 ({t_end-t_start:.1f}s)")
            else:
                out_text = f"FAILURE (HTTP {status})"
                print(f"  ❌ 失败 (HTTP {status})")

            f_log.write(f"--- {task_id} ---\n{out_text}\n\n")
            results.append({"task_id": task_id, "output": out_text, "duration": t_end-t_start})
    
    api_call(f"{API_BASE}/stop", method="POST")
    print(f"\n[Delta] 质量报告已生成: {output_log}")
    return results


# ========== 批次定义 ==========

BATCH_BRAVO = [
    {"test_id": "B-01", "model_name": "Phi-4-mini-instruct-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "f16", "cache-type-v": "f16"}, "n_ctx": 4096},
    {"test_id": "B-02", "model_name": "Phi-4-mini-instruct-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "f16", "cache-type-v": "f16"}, "n_ctx": 16384},
    {"test_id": "B-03", "model_name": "Phi-4-mini-instruct-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo4", "cache-type-v": "turbo4"}, "n_ctx": 16384,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "B-04", "model_name": "Phi-4-mini-instruct-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo4", "cache-type-v": "turbo4"}, "n_ctx": 32768,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "B-05", "model_name": "Phi-4-mini-instruct-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo3", "cache-type-v": "turbo3"}, "n_ctx": 32768,
     "extra_params": {"flash-attn": "on"}},
]

BATCH_CHARLIE = [
    {"test_id": "C-01", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "q8_0", "cache-type-v": "q8_0"}, "n_ctx": 2048},
    {"test_id": "C-02", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "q8_0", "cache-type-v": "q8_0"}, "n_ctx": 4096},
    {"test_id": "C-03", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo4", "cache-type-v": "turbo4"}, "n_ctx": 4096,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "C-04", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo4", "cache-type-v": "turbo4"}, "n_ctx": 8192,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "C-05", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo3", "cache-type-v": "turbo3"}, "n_ctx": 8192,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "C-06", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "turbo4", "cache-type-v": "turbo4"}, "n_ctx": 16384,
     "extra_params": {"flash-attn": "on"}},
    {"test_id": "C-07", "model_name": "Qwen3-8B-Q4_K_M.gguf",
     "kv_params": {"cache-type-k": "q4_0", "cache-type-v": "q4_0"}, "n_ctx": 8192},
]


def main():
    batch = sys.argv[1] if len(sys.argv) > 1 else "bravo"

    if batch == "bravo":
        run_batch("Bravo", BATCH_BRAVO)
    elif batch == "charlie":
        run_batch("Charlie", BATCH_CHARLIE)
    elif batch == "delta":
        # 针对当前唯一的优胜者执行：Phi-4-Mini 16k turbo4
        run_quality_tests(
            model_name="Phi-4-mini-instruct-Q4_K_M.gguf",
            kv_params={"cache-type-k": "turbo4", "cache-type-v": "turbo4"},
            n_ctx=16384,
            extra_params={"flash-attn": "on"}
        )
    elif batch == "all":
        run_batch("Bravo", BATCH_BRAVO)
        run_batch("Charlie", BATCH_CHARLIE)
    else:
        print(f"用法: python3 test_sweetspot.py [bravo|charlie|all]")
        sys.exit(1)


if __name__ == "__main__":
    main()
