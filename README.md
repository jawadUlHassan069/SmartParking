# SmartPark

Parking occupancy analysis and prediction, built as the semester project for Numerical Analysis Lab (GSL-321), Bahria University Karachi Campus, BSE-7A.

The idea is simple. Given a history of how full a car park was at different times, can we estimate how full it was in between readings, how fast it was filling, how much total demand it handled, and when it will probably run out of space?

Each of those questions maps to a numerical method from the lab manual, and the project wraps them in a forecasting model, an API, a dashboard and a chat assistant.

## Scope

SmartPark is software only. It uses no cameras, sensors, gates or live hardware. It runs on the UCI Birmingham Parking dataset (30 car parks, 35,717 records from 2016), so the results demonstrate the approach. They do not show live availability in Karachi or anywhere else.

## The numerical methods

| Question | Method | Lab |
|---|---|---|
| How full was it between two readings? | Linear (first-order Lagrange) interpolation | 7 |
| Is it filling or emptying, and how fast? | First finite difference (spaces per minute) | 8 |
| Where are the peaks? | Rate changes sign from positive to negative | 8 |
| How much total demand did it handle? | Trapezoidal rule with unequal segments | 10 |
| When will it reach capacity? | Bisection on `forecast(t) - capacity = 0` | 4 |

A few decisions that matter for correctness:

- Interpolation refuses to extrapolate. Asking for a time outside the two readings is an error.
- Only a positive-to-negative rate change counts as a peak. Negative-to-positive is a low point.
- The trapezoidal rule can skip large gaps, so overnight periods with no data are not counted as usage.
- Bisection needs a sign change at both ends. If a car park never fills in the window, the code returns `None` rather than inventing a time.

## Tech stack

| Part | Technology |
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
| Ifrahim Yousuf | 02-131232-018 |
| Safwan Marwat | 02-131232-057 |


Course instructor: Engr. Adnan Ur Rehman. Lab instructor: Engr. Hashim Raza.
