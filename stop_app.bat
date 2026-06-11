@echo off
echo Stopping Streamlit app on port 8501...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8501 ^| findstr LISTENING') do (
  taskkill /PID %%a /F
)
echo Done.
pause
