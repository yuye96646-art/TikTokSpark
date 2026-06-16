@echo off
echo ========================================
echo   抖音火花续期 - 服务器安装脚本
echo ========================================
echo.

echo [1/3] 安装 Python 依赖...
pip install fastapi uvicorn playwright apscheduler python-multipart -q
echo 完成.
echo.

echo [2/3] 安装 Chromium 浏览器...
python -m playwright install chromium
echo 完成.
echo.

echo [3/3] 设置防火墙...
netsh advfirewall firewall add rule name="Douyin Spark" dir=in action=allow protocol=TCP localport=8000
echo 完成.
echo.

echo ========================================
echo  安装完成！运行 start_server.bat 启动服务
echo ========================================
pause
