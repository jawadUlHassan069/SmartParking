# SmartPark — System Architecture

> SmartPark is a Numerical Analysis Lab project that presents historical parking occupancy, applies numerical methods to occupancy data, and provides an authenticated AI assistant.
>
> This document describes the implementation currently present in the repository. It distinguishes implemented functionality from planned or unfinished ML functionality.

## 1. System overview

SmartPark is organized into three main application layers:

- **Frontend:** React application with Calculator, Facilities, Forecast, Assistant, and Account tabs.
- **Backend:** FastAPI REST API. It coordinates validation, database access, numerical calculations, authentication, and the assistant.
- **Data and computation:** SQLAlchemy models/database, a pure-Python numerical engine, a same-day linear forecasting helper, and a LangGraph assistant that calls backend tools.

```mermaid
flowchart TB
    User[User / Browser]
    UI[React frontend\nCalculator · Facilities · Forecast · Assistant · Account]
    API[FastAPI application\nbackend/main.py]
    DB[(SQLite or PostgreSQL)]
    Loader[Dataset loader\nbackend/load_data.py]
    CSV[UCI Parking Birmingham CSV\nbackend/data/dataset.csv]
    NA[NA engine\nbackend/na_engine.py]
    Forecast[Forecast helper\nbackend/forecast.py]
    Auth[Authentication\nbackend/auth.py + auth_routes.py]
    Guard[Login Guard\nbackend/login_guard.py]
    Agent[LangGraph agent\nbackend/agent.py]
    LLM[Configured LLM provider]

    User --> UI
    UI <-->|HTTP / JSON| API
    API <--> DB
    CSV --> Loader --> DB
    API --> NA
    API --> Forecast
    Forecast --> NA
    API --> Auth
    Auth --> Guard
    Guard --> NA
    API --> Agent
    Agent <--> LLM
    Agent --> DB
    Agent --> NA
```

## 2. Repository layout

```text
SmartParking/
├── .github/
│   └── workflows/
│       └── ci.yml                 # Backend tests and frontend checks
├── assets/
│   └── banner.svg                 # Repository banner
├── backend/
│   ├── .env.example               # Example environment configuration
│   ├── agent.py                   # LangGraph assistant and its tools
│   ├── auth.py                    # Argon2 password helpers and JWT helpers
│   ├── auth_routes.py             # Register, login, /me, guard-status routes
│   ├── db.py                      # SQLAlchemy engine and DB sessions
│   ├── forecast.py                # Same-day straight-line forecast helper
│   ├── load_data.py               # CSV cleaning and database import
│   ├── login_guard.py             # Failed-login scoring and delays
│   ├── main.py                    # FastAPI application and REST endpoints
│   ├── models.py                  # SQLAlchemy database models
│   ├── na_engine.py               # Numerical Analysis functions
│   ├── requirements.txt           # Python dependencies
│   ├── test_agent.py              # Assistant tests
│   ├── test_api.py                # API tests
│   ├── test_auth.py               # Authentication and login-guard tests
│   ├── test_auth_integration.py   # Authentication request-flow tests
│   ├── test_availability.py       # Availability tests
│   ├── test_db.py                 # Database model tests
│   ├── test_na_engine.py          # Core numerical-method tests
│   └── test_na_engine_2.py        # Additional numerical-method tests
├── frontend/
│   ├── package.json
│   ├── package-lock.json
│   └── src/
│       ├── App.jsx                # App shell and tab navigation
│       ├── AuthContext.jsx        # Shared frontend authentication state
│       ├── LoginForm.jsx          # Reusable sign-in form
│       ├── api.js                 # API base URL and JSON fetch helper
│       └── tabs/
│           ├── Assistant.jsx
│           ├── Auth.jsx
│           ├── Calculator.jsx
│           ├── Facilities.jsx
│           └── Forecast.jsx
├── conftest.py                    # Adds backend/ to pytest import path
├── .gitignore
└── README.md
```

The parking CSV is expected at `backend/data/dataset.csv`. The `data/` directory is ignored by Git, so the dataset is not necessarily included in a fresh clone.

## 3. Frontend architecture

`frontend/src/App.jsx` is the application shell. It wraps the tabbed application in `AuthProvider` and displays the five main tabs:

| Tab | Main component | Purpose |
|---|---|---|
| Calculator | `tabs/Calculator.jsx` | Calls the manual numerical calculator endpoints. |
| Facilities | `tabs/Facilities.jsx` | Selects a car park and displays historical occupancy information. |
| Forecast | `tabs/Forecast.jsx` | Displays same-day occupancy/availability estimates using the current backend helper. |
| Assistant | `tabs/Assistant.jsx` | Sends user questions to the authenticated `/chat` endpoint. |
| Account | `tabs/Auth.jsx` | Registration, login, account status, and logout UI. |

`AuthContext.jsx` stores the JWT and username in React state. The token is held in memory; it is not persisted to `localStorage` or `sessionStorage`. A browser refresh therefore clears the frontend login state and requires the user to sign in again.

`api.js` centralizes the API base URL and provides `apiFetch()` for JSON requests. The current API base URL is hardcoded to `http://127.0.0.1:8000`, so it must be changed/configured for a deployed backend.

## 4. Backend architecture

### `backend/main.py` — FastAPI application

This file creates the FastAPI app, registers the authentication router, configures CORS, handles `ValueError` responses, and defines the parking API endpoints.

The main endpoint groups are:

| Endpoint | Purpose |
|---|---|
| `GET /health` | Server liveness check. |
| `GET /interpolate` | Manual first-order Lagrange interpolation. |
| `GET /rate` | Manual first finite-difference rate. |
| `POST /peaks` | Finds occupancy peaks from supplied readings. |
| `POST /utilization` | Calculates trapezoidal accumulated utilization. |
| `GET /time-to-capacity` | Manual bisection-based time-to-capacity calculation. |
| `GET /facilities` | Lists parking facilities. |
| `GET /facilities/{facility_id}/occupancy` | Returns historical occupancy records. |
| `GET /facilities/{facility_id}/analysis` | Returns rates, peaks, and utilization analysis. |
| `GET /facilities/{facility_id}/availability` | Estimates availability for a selected time. |
| `GET /facilities/{facility_id}/time-to-capacity` | Estimates when a facility reaches capacity. |
| `GET /facilities/{facility_id}/forecast` | Currently returns HTTP 501 while the trained ML model is not integrated. |
| `GET /model/metrics` | Currently returns HTTP 501 while the trained model has not been evaluated. |
| `POST /chat` | Authenticated endpoint that calls the LangGraph assistant. |

The basic numerical calculator endpoints accept user-supplied values and do not require database access. Facility endpoints use a SQLAlchemy session provided through the `get_session` dependency.

### `backend/na_engine.py` — core numerical engine

This module contains standalone Python functions. It deliberately has no FastAPI or database dependency, so the methods can be called by API code and unit tests independently.

| Function | Numerical Analysis topic | Role in SmartPark |
|---|---|---|
| `interpolate()` | Lab 7 — first-order Lagrange interpolation | Estimates occupancy between two known readings and rejects extrapolation. |
| `rate_of_change()` | Lab 8 — first finite difference | Calculates spaces gained/lost per minute. |
| `rates()` | Lab 8 — consecutive differences | Calculates rates for each neighbouring pair of readings. |
| `find_peaks()` | Lab 8 — rate sign change | Detects positive-to-negative rate transitions. |
| `trapezoidal()` | Lab 10 — trapezoidal rule | Calculates area under the occupancy curve, with optional large-gap skipping. |
| `bisection()` | Lab 4 — root finding | Finds a root when the interval brackets a sign change. |
| `time_to_capacity()` | Lab 4 — bisection application | Solves `forecast(t) - capacity = 0`; returns `None` when the interval does not bracket a crossing. |

The engine uses minutes as its time unit and spaces/cars as its occupancy unit. The facility analysis code processes calendar dates separately to avoid joining readings from different days.

### `backend/forecast.py` — current forecasting helper

This module is a **placeholder**, not the trained machine-learning model. It uses the latest one or two readings from the selected calendar day to produce a straight-line occupancy forecast. It uses the first finite difference to estimate the rate and applies the numerical engine for the calculations.

The helper follows the documented operating window of 08:00–16:30, does not use readings from a previous day, and does not forecast beyond closing time. The public ML forecast endpoint (`/facilities/{facility_id}/forecast`) and model metrics endpoint (`/model/metrics`) currently return HTTP 501 until the trained model is integrated.

## 5. Data ingestion and database

### Data ingestion — `backend/load_data.py`

Run the loader from the backend directory:

```bash
python load_data.py
```

It reads `backend/data/dataset.csv`, cleans the rows, and inserts facilities and occupancy records into the configured database. The cleaning steps documented in the code are:

1. Remove rows with missing facility identifiers or missing/zero capacity.
2. Parse `LastUpdated` as a datetime and remove invalid timestamps.
3. Remove duplicate `(SystemCodeNumber, LastUpdated)` readings.
4. Clip negative occupancy values to zero.
5. Clip occupancy values above the facility capacity to capacity.
6. Sort by facility and timestamp before inserting.

The loader checks for existing facilities/readings so it can be run again without intentionally duplicating existing records. It prints counts of cleaned, inserted, and skipped rows.

### Database connection — `backend/db.py`

SQLAlchemy is used for database access. The connection is controlled by `DATABASE_URL` in `backend/.env`:

- If `DATABASE_URL` is set, that database is used (PostgreSQL is the documented deployment example).
- If it is not set, the application falls back to a SQLite database file at `backend/smartpark.db`.

`get_session()` provides a session to FastAPI endpoints and closes it after the request. `create_all_tables()` creates missing tables during application startup.

### Database models — `backend/models.py`

| Model | Table | Purpose |
|---|---|---|
| `ParkingFacility` | `parking_facility` | Facility name and parking capacity. |
| `OccupancyRecord` | `occupancy_record` | Timestamped occupancy for a facility. A facility/timestamp pair is unique. |
| `PredictionRecord` | `prediction_record` | Intended storage for saved predictions; the model docstring marks it as unused until the model is built. |
| `User` | `user` | Username and Argon2 password hash. |
| `LoginAttempt` | `login_attempt` | Timestamp and success/failure result for login attempts. |

## 6. Authentication and login protection

Authentication is split between the frontend and backend:

- `frontend/src/tabs/Auth.jsx` and `LoginForm.jsx` collect credentials and call the authentication endpoints.
- `backend/auth_routes.py` implements registration, login, current-user and guard-status endpoints.
- `backend/auth.py` hashes/verifies passwords with Argon2 and creates/decodes JWTs using HS256.
- `backend/models.py` stores users and login attempts.
- `frontend/src/AuthContext.jsx` keeps the access token in React memory and exposes login/logout actions.

### Registration flow

1. The frontend sends `POST /auth/register` with username and password.
2. The backend checks username uniqueness and the minimum password length.
3. The password is hashed with Argon2.
4. The user record is saved. The plaintext password is not stored.

### Login flow

1. The frontend sends `POST /auth/login`.
2. `login_guard.py` calculates the username's recent failed-login score.
3. If the score reaches the configured limit, the backend returns HTTP 429 and a retry delay before checking the password.
4. Otherwise, the backend applies the calculated delay, verifies the Argon2 hash, and records the attempt.
5. On success, `auth.py` creates a signed JWT containing the user ID (`sub`), username, and expiration.
6. The frontend keeps the token in memory.

The default token lifetime is 60 minutes and is configurable through `TOKEN_LIFETIME_MINUTES`. The JWT signing key is supplied through `SECRET_KEY`; the app refuses to load the authentication helper if the key is missing.

### Protected requests

The frontend sends the token in the HTTP header:

```http
Authorization: Bearer <token>
```

`get_current_user()` in `auth_routes.py` checks the header and verifies the JWT. The current protected endpoints are `GET /auth/me`, `GET /auth/guard-status`, and `POST /chat`. The parking data and numerical endpoints are currently public; authentication is not applied globally to all routes.

### Numerical methods used by the login guard

`login_guard.py` applies the numerical methods in a security-related context:

| Method | Login guard use |
|---|---|
| Exponential decay formula | Weights recent failed attempts more heavily than older failures. |
| First finite difference (`rate_of_change`) | Flags rapid bursts of failed attempts. |
| Interpolation (`interpolate`) | Looks up a delay from the configured score/delay table. |
| Bisection (`bisection`) | Estimates when the decayed failure score falls below the lockout threshold. |
| Trapezoidal rule (`trapezoidal`) | Estimates the area under the failed-attempt activity curve over the last hour. |

The guard is an educational implementation. The source code notes that a production system would commonly use a dedicated rate-limit store such as Redis with expiry/TTL behavior. Current attempt scoring is keyed by username; it is not a complete IP-based abuse-prevention system.

## 7. AI assistant architecture

`backend/agent.py` implements a small LangGraph graph. The assistant is not intended to calculate parking values itself. It selects a tool, the Python tool function retrieves/calculates the result, and the LLM explains the result in natural language.

The available tools are:

- `list_facilities`
- `get_occupancy`
- `get_analysis`
- `get_availability`
- `get_time_to_capacity`

The graph has two nodes:

1. **`llm_node`:** sends the conversation and tool schemas to the configured LLM. If the model requests a tool, routing continues to `tool_node`.
2. **`tool_node`:** executes the requested Python tool and appends its result as a tool message. Control returns to `llm_node` so the model can produce the final answer.

The `/chat` route validates the user's JWT before invoking `run_agent()`. The LLM configuration is read from environment variables: `OPENAI_API_KEY`, `LLM_MODEL`, and optionally `OPENAI_BASE_URL`. The API key is server-side configuration; it should not be placed in frontend code or committed to Git.

The assistant's system prompt says to use tools for numeric facts, treat the dataset as historical rather than live data, avoid combining readings from different dates, and stay within the 08:00–16:30 operating window.

## 8. Environment configuration

Start from the example file:

```bash
cd backend
cp .env.example .env
```

Set values appropriate for the local environment. Important variables include:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Optional database connection string. If absent, SQLite is used. |
| `SECRET_KEY` | Required JWT signing secret. Use a long, random, private value. |
| `TOKEN_LIFETIME_MINUTES` | JWT lifetime in minutes; defaults to 60. |
| `OPENAI_API_KEY` | Required only when using the AI assistant. |
| `LLM_MODEL` | LLM model name; the code defaults to `gpt-4o-mini`. |
| `OPENAI_BASE_URL` | Optional custom API base URL, e.g. an OpenRouter-compatible endpoint. |

Never commit the real `.env` file or real API keys. The repository `.gitignore` excludes `.env` and database files.

## 9. Local development

### Backend

From the repository root, install dependencies:

```bash
pip install -r backend/requirements.txt
```

Set up `backend/.env` as described above, then start the API:

```bash
cd backend
python -m uvicorn main:app --reload
```

FastAPI's interactive API documentation is available at `http://127.0.0.1:8000/docs` while the server is running.

### Load the dataset

Place the CSV at `backend/data/dataset.csv`, then run:

```bash
cd backend
python load_data.py
```

The API can start without the CSV import, but facility/history features need the relevant database records to be present.

### Frontend

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

The frontend currently expects the backend at `http://127.0.0.1:8000` (see `frontend/src/api.js`).

## 10. Testing and continuous integration

Run the backend tests from the repository root:

```bash
python -m pytest -v
```

The backend test files cover the numerical engine, API endpoints, database models, authentication/login guard, availability, and the agent. `conftest.py` adds `backend/` to Python's import path for the test suite.

Run frontend checks from `frontend/`:

```bash
npm ci
npm run lint
npm run build
```

GitHub Actions runs these checks through `.github/workflows/ci.yml` on pushes and pull requests targeting `main`:

- Backend job: installs `backend/requirements.txt` and runs `python -m pytest -q`.
- Frontend job: installs with `npm ci`, runs Oxlint, and builds the Vite application.

## 11. Current implementation boundaries

The following distinctions are important when describing the project:

- The parking dataset is historical; the application should not be described as showing live sensor occupancy.
- `forecast.py` currently contains a straight-line placeholder based on recent same-day readings. It is not the trained ML forecasting model.
- `/facilities/{facility_id}/forecast` and `/model/metrics` currently return HTTP 501 because the trained model is not integrated/evaluated.
- `PredictionRecord` exists as a database model but is documented as unused until prediction persistence is implemented.
- JWT authentication currently protects account-related routes and `/chat`, not all parking endpoints.
- The frontend stores the JWT in memory, so refreshing the browser clears its login state.
- The login guard is an educational numerical-method demonstration, not a complete production-grade abuse prevention service.

---

For endpoint details, request/response schemas, and interactive API testing, run the backend and open `http://127.0.0.1:8000/docs`.
