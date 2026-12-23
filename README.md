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
| Frontend | React |
| Backend | Python, FastAPI (REST) |
| Data processing | Pandas, NumPy |
| Forecasting | scikit-learn |
| Database | PostgreSQL |
| Assistant | LangGraph with an API-based LLM |

## Modules

1. Dataset preparation and database
2. Frontend dashboard
3. ML forecasting
4. Numerical analysis engine
5. Assistant and backend/tool integration

## Status

| Module | State |
|---|---|
| Numerical analysis engine | Done, with tests |
| API (FastAPI) | In progress |
| Dataset and database | Not started |
| Forecasting | Not started |
| Dashboard | Not started |
| Assistant | Not started |

## Database design

- `ParkingFacility` (facility_id, name, capacity)
- `OccupancyRecord` (record_id, facility_id, timestamp, occupied_spaces)
- `PredictionRecord` (prediction_id, facility_id, target_time, predicted_occupancy, model_version, created_at)

A facility has many occupancy records and many prediction records.

## Running what exists

The numerical engine has no dependencies beyond Python. To run its tests:

```
pip install pytest
python -m pytest
```

To start the API once `main.py` is in place:

```
pip install "fastapi[standard]"
fastapi dev main.py
```

Interactive docs appear at `http://127.0.0.1:8000/docs`.

## Running the whole app

You need Python 3.13 (not 3.14) and Node.js.

1. Put `dataset.csv` (UCI Parking Birmingham) and `smartpark_model.joblib` in
   `backend/data/`. Neither is in git. Without the model file, forecasts use a
   straight line.
2. Double-click `start.bat`, or run `py -3.13 run.py`.

The first run needs internet and takes a few minutes. It installs everything,
creates `backend/.env`, loads the dataset and builds the website. After that it
starts offline. The app opens at `http://127.0.0.1:8000`. Press Ctrl+C in its
window to stop it.

The assistant also needs `OPENAI_API_KEY` in `backend/.env`.

To work on the frontend with live reload, keep `start.bat` running and run
`npm run dev` in `frontend/`.

## Layout

```
na_engine.py        numerical methods, plain Python
test_na_engine.py   tests with hand-checked expected values
main.py             FastAPI endpoints
```

## Team

| Name | Enrollment |
|---|---|
| Jawad Ul Hassan | 02-131232-069 |
| Salman Khan | 02-131232-121 |
| Safwan Marwat| 02-131232-051 |
| Ifrahim Yousuf | 02-131232-018 |


Course instructor: Engr. Adnan Ur Rehman. Lab instructor: Engr. Hashim Raza.
