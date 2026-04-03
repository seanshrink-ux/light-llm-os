#!/usr/bin/env python3
import psutil
import time
import json
import argparse
import datetime
import sys
import subprocess
import os

WORKSPACE = "/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"

def get_vm_stat_swap():
    """获取 macOS 系统级的全局 Swap Pageins/Pageouts 作为 OOM 临界最核心指标"""
    try:
        output = subprocess.check_output(["vm_stat"]).decode("utf-8")
        swap_ins = 0
        swap_outs = 0
        for line in output.split('\n'):
            if "Pageins" in line:
                swap_ins = int(line.split(':')[1].strip().strip('.'))
            elif "Pageouts" in line:
                swap_outs = int(line.split(':')[1].strip().strip('.'))
        return swap_ins, swap_outs
    except:
        return 0, 0

def main():
    parser = argparse.ArgumentParser(description="TurboQuant M4 Resource Probe")
    parser.add_argument("--pid", type=int, required=True, help="Target PID to monitor (e.g., from m3_launcher)")
    parser.add_argument("--interval", type=float, default=1.0, help="Sampling interval in seconds")
    parser.add_argument("--log-dir", type=str, required=True, help="Path for telemetry log drops")
    parser.add_argument("--max-mem-percent", type=float, default=88.0, help="Watchdog limit: kill process if system memory exceeds this %")
    args = parser.parse_args()

    pid = args.pid
    
    if not psutil.pid_exists(pid):
        print(f"[Probe] 错误: PID {pid} 不存在，探针自动退出。")
        sys.exit(1)

    process = psutil.Process(pid)
    # 使用 UTC 时间作为纯数据的绝对基准
    timestamp_str = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')
    os.makedirs(args.log_dir, exist_ok=True)
    log_file = os.path.join(args.log_dir, f"telemetry_{pid}_{timestamp_str}.jsonl")
    
    print(f"[Probe] 静默旁路探针已挂载，正监控 PID {pid} (间隔 {args.interval}s)...")
    print(f"[Probe] 机读数据流向: {log_file}")
    
    # 建立探针基线，用于计算增量 (Delta)
    base_pageins, base_pageouts = get_vm_stat_swap()
    
    with open(log_file, "a") as f:
        while psutil.pid_exists(pid):
            try:
                mem_info = process.memory_info()
                cpu_percent = process.cpu_percent(interval=args.interval)
                
                # 计算受压引起的系统级内存交换波动
                current_ins, current_outs = get_vm_stat_swap()
                delta_ins = current_ins - base_pageins
                delta_outs = current_outs - base_pageouts
                
                # 更新游标
                base_pageins, base_pageouts = current_ins, current_outs
                
                sys_mem = psutil.virtual_memory()
                
                # Check watchdog limit
                if args.max_mem_percent > 0 and sys_mem.percent >= args.max_mem_percent:
                    data = {
                        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        "pid": pid,
                        "event": "WATCHDOG_KILL",
                        "reason": f"System memory at {sys_mem.percent}% (>= limit {args.max_mem_percent}%)"
                    }
                    f.write(json.dumps(data) + "\n")
                    f.flush()
                    os.fsync(f.fileno())  # 强制物理落盘，防止崩溃前数据丢失
                    process.kill()
                    break

                data = {
                    "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "pid": pid,
                    "measurements": {
                        "cpu_active_percent": cpu_percent,
                        "process_rss_mb": round(mem_info.rss / (1024 * 1024), 2),
                        "process_vms_mb": round(mem_info.vms / (1024 * 1024), 2),
                        "sys_mem_percent": sys_mem.percent,
                        "sys_swap_pageins_delta": delta_ins, 
                        "sys_swap_pageouts_delta": delta_outs
                    }
                }
                
                # 严格按 JSON Lines 格式单行输出
                f.write(json.dumps(data) + "\n")
                f.flush()
                os.fsync(f.fileno())  # 物理落盘保证
                
            except psutil.NoSuchProcess:
                data = {
                    "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "pid": pid,
                    "event": "PROCESS_TERMINATED"
                }
                f.write(json.dumps(data) + "\n")
                break
            except Exception as e:
                # 探针应当尽量无声失败，以防破坏日志流纯度
                pass
                
    print(f"\n[Probe] 推理进程已消亡。遥测日志关闭。")

if __name__ == "__main__":
    main()
