@echo off
rem Keeps the engine running in the background; it fires at the times in config.json (Tehran time by default).
cd /d %~dp0
if not exist logs mkdir logs
python -u jobs.py serve >> logs\serve.log 2>&1
