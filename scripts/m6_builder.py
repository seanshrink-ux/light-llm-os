#!/usr/bin/env python3
import os
import sys
import subprocess
import shutil

WORKSPACE = "/Volumes/AI_Drive/AI_SANDBOX/light-llm-os"
BUILD_DIR = os.path.join(WORKSPACE, "engines/custom_builder")
ENGINES_BIN_DIR = "/Users/ai_lab/AI/Assets/bin"

def main():
    if len(sys.argv) < 3:
        print("[Builder] Error: Missing arguments. Usage: m6_builder.py <repo_url> <branch> [cmake_flags...]")
        sys.exit(1)

    repo_url = sys.argv[1]
    branch = sys.argv[2]
    cmake_flags = sys.argv[3:] if len(sys.argv) > 3 else []
    
    print(f"[Builder] =========================================")
    print(f"[Builder] Starting Custom Engine Build...")
    print(f"[Builder] Target Repo: {repo_url}")
    print(f"[Builder] Branch: {branch}")
    print(f"[Builder] Extra CMake Flags: {cmake_flags}")
    print(f"[Builder] =========================================")

    # 1. 清理构筑区
    if os.path.exists(BUILD_DIR):
        print("[Builder] Clearing previous build workspace...")
        shutil.rmtree(BUILD_DIR)
    
    # 2. 克隆特定分支
    print("[Builder] Cloning repository...")
    clone_cmd = ["git", "clone", "--depth", "1", "--branch", branch, repo_url, BUILD_DIR]
    res = subprocess.run(clone_cmd)
    if res.returncode != 0:
        print("[Builder] Error: Git clone failed.")
        sys.exit(1)
        
    # 3. 执行纯净的脱水 C++ 编译
    print("[Builder] Generating CMake build scripts...")
    build_sys_dir = os.path.join(BUILD_DIR, "build")
    os.makedirs(build_sys_dir, exist_ok=True)
    
    # 植入标志性 Mac 最佳实践参数 (禁用无用项，强开 Metal)
    cmake_cmd = ["cmake", "..", "-DGGML_METAL=ON", "-DBUILD_SHARED_LIBS=OFF"] + cmake_flags
    res = subprocess.run(cmake_cmd, cwd=build_sys_dir)
    if res.returncode != 0:
        print("[Builder] Error: CMake configuring failed.")
        sys.exit(1)
        
    print("[Builder] Running Make...")
    make_cmd = ["make", "llama-server", "-j4"]
    res = subprocess.run(make_cmd, cwd=build_sys_dir)
    if res.returncode != 0:
        print("[Builder] Error: Compilation failed.")
        sys.exit(1)
        
    # 4. 暴力替换上线
    print("[Builder] Verification: Locating built binary...")
    target_bin = os.path.join(build_sys_dir, "bin", "llama-server")
    if not os.path.exists(target_bin):
        # Fallback to root if build/bin isn't used by the custom repo
        target_bin = os.path.join(build_sys_dir, "llama-server")
        if not os.path.exists(target_bin):
            print("[Builder] Fatal: Compiled binary 'llama-server' not found!")
            sys.exit(1)
            
    # 备份原有主线并覆盖
    print(f"[Builder] Overwriting primary engine at {ENGINES_BIN_DIR}...")
    os.makedirs(ENGINES_BIN_DIR, exist_ok=True)
    dest_path = os.path.join(ENGINES_BIN_DIR, "llama-server")
    
    if os.path.exists(dest_path):
        backup_path = dest_path + ".bak"
        shutil.move(dest_path, backup_path)
        print(f"[Builder] Old engine backed up to {backup_path}")
        
    shutil.copy(target_bin, dest_path)
    os.chmod(dest_path, 0o755)
    
    print("[Builder] =========================================")
    print("[Builder] Engine Build & Integration SUCCESS.")
    print("[Builder] You can now return to Inference Mode.")
    print("[Builder] =========================================")

if __name__ == "__main__":
    main()
