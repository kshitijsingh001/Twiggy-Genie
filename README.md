# Twiggy Genie
Food ordering agent: FastAPI, Streamlit, MCP, Groq, SQLite (PostgreSQL in production).

## Run (Windows PowerShell, Python 3.12+)
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope Process RemoteSigned
    pip install -r requirements.txt
    Copy-Item .env.example .env       # add GROQ_API_KEY for AI chat
    python -m backend.seed
    streamlit run frontend/app.py     # starts the backend too

UI: http://localhost:8501. Swagger: http://127.0.0.1:8000/docs.
Backend alone: `uvicorn backend.main:app --port 8000`.
Tests: `python -m pytest -q`. Evals (backend running, key set): `python evaluate.py`.

## Architecture
```mermaid
flowchart LR
  UI[Streamlit] -->|REST| API[FastAPI]
  API --> AG[agent.py] -->|tool calling| GROQ[Groq]
  AG -->|MCP client| MCP[/mcp: 8 tools/]
  EXT[MCP Inspector or Cursor] --> MCP
  API --> S[service.py + rules.py]
  MCP --> S
  S --> DB[(SQLite / Neon)]
```

## MCP
Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order.
1. Get a token: `Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'`
2. Run `npx @modelcontextprotocol/inspector` (needs Node), choose Streamable HTTP, URL `http://127.0.0.1:8000/mcp`, header `Authorization: Bearer <token>`.
`pytest` also calls all 8 tools with the Python MCP client.

## Deploy (not done yet)
- Database: create a Neon database and copy its URL.
- Backend (Render web service): build `pip install -r requirements.txt`, start `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, set DATABASE_URL, GROQ_API_KEY, PYTHON_VERSION.
- Frontend (Streamlit Community Cloud): main file `frontend/app.py`, set BACKEND_URL to the Render URL.
- Rate-limit `/api/eval/token` and `/api/login` before sharing widely.

## Interview explanation
Streamlit is only the screen. FastAPI exposes the commerce API. All business and safety rules are in service.py and rules.py, so REST, MCP and the chat agent share them. The LLM picks tools but never gets place_order: code places the order after the user's yes, using a 5-minute confirmation id tied to the exact cart. A write at the start of each cart or order transaction locks it, so parallel requests cannot lose items or order twice.

## Known limits
- An external MCP client can call preview then place itself; the server cannot prove a human agreed.
- Text parsing is rule-based ("no butter chicken" saves a dairy allergy).
- One token per user: logging in elsewhere logs out the first session.
- ETA is measured from the city centre; restaurant open_hours are not enforced (only is_open).
- No voice, preference memory or push tracking. Order status advances every 30 seconds.
