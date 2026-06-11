@echo off
cd /d "%~dp0"
echo Starting Literature Manager...
echo App name: 小鸡毛文献库
python main.py init
python -m streamlit run app.py
pause
