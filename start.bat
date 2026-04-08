@echo off
echo ========================================
echo   Ascend Dashboard 启动脚本
echo ========================================
echo.

REM 检查 Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)

REM 检查依赖
pip show flask >nul 2>&1
if errorlevel 1 (
    echo [安装] 正在安装依赖...
    pip install -r requirements.txt
)

echo.
echo [启动] 后端服务运行在 http://localhost:5000
echo [访问] 请在浏览器打开:
echo.
echo   - 主页:      http://localhost:5000/
echo   - 性能数据:  http://localhost:5000/performance.html
echo.
echo ========================================
echo.

python server.py
