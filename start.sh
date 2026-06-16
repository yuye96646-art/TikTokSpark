#!/bin/bash
# 抖音火花续期工具 — 服务器启动脚本
# 依赖: Xvfb, Python 3.10+, playwright (已安装 chromium)
# 用法: chmod +x start.sh && ./start.sh

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

# 启动虚拟显示器（让无头服务器可以运行"有头"浏览器）
echo "[start.sh] 正在启动 Xvfb 虚拟显示器 :99 ..."
Xvfb :99 -screen 0 1024x768x16 &
XVFB_PID=$!
export DISPLAY=:99

# 退出时自动清理
cleanup() {
    echo "[start.sh] 正在关闭..."
    kill $XVFB_PID 2>/dev/null || true
}
trap cleanup EXIT

# 等待 Xvfb 就绪
sleep 1

echo "[start.sh] 正在启动 uvicorn，监听 0.0.0.0:8000 ..."
uvicorn app:app --host 0.0.0.0 --port 8000 &
UVICORN_PID=$!

# 等待 uvicorn；收到信号时 trap 会自动清理两个进程
wait $UVICORN_PID
