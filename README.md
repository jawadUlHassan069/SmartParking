# SmartPark

Semester project for **Numerical Analysis Lab (GSL-321)**  
Bahria University Karachi Campus — BSE-7A

Applies five numerical methods from the lab manual to UCI Parking Birmingham data
(≈35 000 readings, 30 car parks, 2016). The methods are the core of the project;
the API, database, frontend, and assistant are built to present them.

---

## Project Status

| Module | Status |
|---|---|
| `na_engine.py` — 5 numerical methods | ✅ Done |
| `main.py` — REST API (all endpoints) | ✅ Done |
| `models.py`, `db.py` — SQLAlchemy ORM | ✅ Done |
| `load_data.py` — CSV cleaner + loader | ✅ Done |
| `forecast.py` — placeholder forecast stub | ✅ Done (straight-line placeholder) |
| `agent.py` — LangGraph assistant | ✅ Done |
| `auth.py`, `login_guard.py`, `auth_routes.py` — accounts + sign-in guard | ✅ Done |
| Frontend — React + Vite, 5 tabs incl. Account | ✅ Done (plain-language redesign) |
| **ML forecasting model** | ❌ Not started (student builds separately) |
| **Dataset loading** | ❌ Pending — place CSV and run `load_data.py` |

---

## Requirements

- Python 3.14
- Node.js 18+ and npm

---

## Setup

### 1. Clone / download the project

```
cd SmartParking
```

### 2. Backend — install dependencies

```
cd backend
pip install -r requirements.txt
```

### 3. Create the environment file

```
cp .env.example .env
```

Open `backend/.env` and fill in your values:

```
DATABASE_URL=postgresql://user:password@localhost:5432/smartpark
# Leave DATABASE_URL empty to use SQLite (smartpark.db) — fine for local dev.

SECRET_KEY=<random hex>        # REQUIRED — the app refuses to start without it
TOKEN_LIFETIME_MINUTES=60

OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
```

Generate a `SECRET_KEY` with:
`python -c "import secrets; print(secrets.token_hex(32))"`

If `DATABASE_URL` is not set, the backend uses SQLite automatically.  
If `OPENAI_API_KEY` is not set, `POST /chat` returns a friendly 503.

**Using an OpenRouter key instead of OpenAI?** Set:

```
OPENAI_API_KEY=sk-or-v1-...
OPENAI_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openai/gpt-4o-mini     # must be an OpenRouter model name
```

Leave `OPENAI_BASE_URL` empty to target OpenAI directly.

If the provider rejects the key, `/chat` returns a friendly JSON 502
(with CORS headers); a provider rate limit returns 429. The full technical
error is logged on the server only.

### 4. Frontend — install dependencies

```
cd ../frontend
npm install
```

---

## Running

### Backend

Run from the `backend/` folder:

```
python -m uvicorn main:app --reload
```

The API starts at `http://127.0.0.1:8000`.  
Interactive docs: `http://127.0.0.1:8000/docs`

### Frontend

Run from the `frontend/` folder:

```
npm run dev
```

Opens at `http://localhost:5173`.

---

## Loading the dataset

Place the UCI Parking Birmingham CSV at `backend/data/dataset.csv`  
(columns: `SystemCodeNumber`, `Capacity`, `Occupancy`, `LastUpdated`).

Then run from `backend/`:

```
python load_data.py
```

The script prints how many rows each cleaning rule removed and how many records were inserted. Safe to run twice — existing rows are skipped.

**The backend starts and all calculator endpoints work without this step.**  
The Facilities, Forecast, and availability endpoints return empty results until data is loaded.

---

## Running tests

Run from the **project root** (`SmartParking/`):

```
python -m pytest backend/ -v
```

Last full run: **61 passed, 4 skipped, 0 failed**. The skipped tests are the
data-dependent availability and agent-tool tests; they pass once
`load_data.py` has been run.

---

## Accounts and the assistant

The site works without an account. Signing in (Account tab, or the Sign in
button in the top bar) unlocks the assistant chat, which requires a JWT.
Passwords are stored as Argon2 hashes; tokens live in memory in the browser
only. Failed sign-ins are rate-limited by a guard that computes its delays
with the same numerical-method functions used elsewhere in the project.

---

## Numerical methods reference

| Question | Method | Lab | Function |
|---|---|---|---|
| Occupancy between readings | Lagrange interpolation (1st order) | 7 | `interpolate` |
| Rate of filling/emptying | First finite difference | 8 | `rate_of_change` |
| Peaks | Sign-change detection (+ → −) | 8 | `find_peaks` |
| Accumulated utilization | Trapezoidal rule (unequal spacing) | 10 | `trapezoidal` |
| Time until full | Bisection on forecast(t) − capacity = 0 | 4 | `time_to_capacity` |

---

## Architecture

```
React (port 5173) ──HTTP──> FastAPI main.py (port 8000) ──> na_engine.py
                                                         ──> forecast.py
                                                         ──> db.py / models.py
                                                         ──> agent.py (POST /chat)
```

- All maths lives in `na_engine.py`. `main.py` contains no arithmetic.
- `forecast.py` holds a straight-line placeholder. The ML model will replace one lambda inside `get_forecast_function()` without touching anything else.
- The LangGraph agent calls the same functions the HTTP endpoints do, so numbers are always identical.

---

## Files not committed

`.env`, `venv/`, `__pycache__/`, `.pytest_cache/`, `backend/data/`
