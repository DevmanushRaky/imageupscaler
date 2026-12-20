@echo off
start "API" cmd /k "cd /d %~dp0 && .venv\Scripts\python -m uvicorn backend.main:app --port 8000"
start "WEB" cmd /k "cd /d %~dp0web && npm run dev"
start http://localhost:3000
