@echo off
rem Keeps the engine running in the background; it fires at the times in config.json (Tehran time by default).
rem If the python process crashes, it restarts after a short delay.
cd /d %~dp0
if not exist logs mkdir logs
:loop
python -u jobs.py serve >> logs\serve.log 2>&1
echo %date% %time% - Process exited with code %errorlevel%. Restarting in 15 seconds... >> logs\serve.log
timeout /t 15 /nobreak >nul
goto loop
