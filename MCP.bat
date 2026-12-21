cd C:\path\ke\Project-buat-MCP
python -m venv .venv
.venv\Scripts\pip install "mcp>=2.0.0" pydantic starlette uvicorn
.venv\Scripts\pip install --no-deps -e .