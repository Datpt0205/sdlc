# Chạy backend API (http://localhost:8000)
Set-Location "$PSScriptRoot\..\apps\api"
uv run uvicorn agentic_platform.main:app --reload --port 8000
