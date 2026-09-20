@echo off
rem Windows entry point for Task Scheduler: runs the engine from its own folder and keeps a log.
cd /d %~dp0
if not exist logs mkdir logs
python jobs.py run >> logs\run.log 2>&1
