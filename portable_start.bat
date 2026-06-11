@echo off
setlocal
cd /d "%~dp0"

echo.
echo ========================================
echo  小鸡毛文献库 - 便携启动
echo ========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo 未检测到 Python。
  echo 请先安装 Python 3.11 或更高版本，并勾选 Add python.exe to PATH。
  echo 下载地址：https://www.python.org/downloads/
  pause
  exit /b 1
)

if not exist ".env" (
  if exist ".env.example" (
    copy ".env.example" ".env" >nul
    echo 已创建 .env。需要 AI 功能时，请在 .env 中填写 OPENAI_API_KEY。
  )
)

if not exist ".venv\Scripts\python.exe" (
  echo 正在创建本地虚拟环境 .venv ...
  python -m venv .venv
  if errorlevel 1 (
    echo 创建虚拟环境失败。
    pause
    exit /b 1
  )
)

echo 正在安装/检查依赖，首次运行可能需要几分钟...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo 依赖安装失败。可以换网络后重新双击本文件。
  pause
  exit /b 1
)

echo 正在初始化本地数据库和目录...
".venv\Scripts\python.exe" main.py init

echo.
echo 启动中：浏览器打开 http://localhost:8501
echo 关闭本窗口即可停止前台服务；也可以使用 stop_app.bat。
echo.
".venv\Scripts\python.exe" -m streamlit run app.py --server.port 8501
pause
