@echo off
echo 抖音火花续期工具 - 启动中...
echo 访问地址: http://你的IP:8000
echo 默认用户: admin（首次启动自动创建）
echo.
cd /d "%~dp0"
python -m uvicorn app:app --host 0.0.0.0 --port 8000
pause
