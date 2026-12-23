<div align="center">

<img src="assets/banner.svg" alt="SmartPark animated banner" width="100%"/>

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&size=22&duration=3000&pause=800&color=38BDF8&center=true&vCenter=true&width=700&lines=Five+numerical+methods+at+the+core;35%2C000+parking+readings%2C+30+car+parks;React+%2B+FastAPI+%2B+PostgreSQL;Numerical+Analysis+Lab+%7C+GSL-321" alt="Typing animation"/>

<br/>

![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-013243?style=for-the-badge&logo=numpy&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-150458?style=for-the-badge&logo=pandas&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white)

**[About](#-about) · [Architecture](#-architecture) · [Status](#-status) · [Database](#-database-design) · [Run it](#-quick-start) · [Team](#-team)**

</div>

---

## 🚗 About

**SmartPark** is our semester project for **Numerical Analysis Lab (GSL-321)** at Bahria University Karachi Campus, BSE-7A.

It applies **five numerical methods** from the lab manual to the **UCI Parking Birmingham** dataset (≈35,000 readings, 30 car parks, 2016).

> [!IMPORTANT]
> The numerical methods are the core of the project. The API, database, frontend and assistant are built to present them.

## 🧭 Architecture

This is the planned design; see [Status](#-status) for what is built.

```mermaid
flowchart LR
    D[(Parking Birmingham data)] --> P[Pandas / NumPy]
    P --> DB[(PostgreSQL)]
    DB --> API{{FastAPI}}
    NA[Numerical Engine] --> API
    ML[scikit-learn Forecasting] --> API
    API --> UI[React Dashboard]
    API <--> AI[LangGraph Assistant]

    classDef core fill:#0ea5e9,stroke:#fff,color:#fff,stroke-width:3px
    class NA core
```

## 🧩 Tech Stack

| Layer | Technology |
|:--|:--|
| 🎨 Frontend | React |
| ⚙️ Backend | Python, FastAPI (REST) |
| 🧹 Data processing | Pandas, NumPy |
| 📈 Forecasting | scikit-learn |
| 🗄️ Database | PostgreSQL |
| 🤖 Assistant | LangGraph with an API-based LLM |

## 📊 Status

| Module | State |
|:--|:--|
| 🧮 Numerical analysis engine | ![Done](https://img.shields.io/badge/Done%2C_with_tests-22c55e?style=flat-square) |
| 🔌 API (FastAPI) | ![In progress](https://img.shields.io/badge/In_progress-f59e0b?style=flat-square) |
| 🗃️ Dataset and database | ![Not started](https://img.shields.io/badge/Not_started-64748b?style=flat-square) |
| 📈 Forecasting | ![Not started](https://img.shields.io/badge/Not_started-64748b?style=flat-square) |
| 🖥️ Dashboard | ![Not started](https://img.shields.io/badge/Not_started-64748b?style=flat-square) |
| 🤖 Assistant | ![Not started](https://img.shields.io/badge/Not_started-64748b?style=flat-square) |

## 🗄️ Database Design

```mermaid
erDiagram
    ParkingFacility ||--o{ OccupancyRecord : has
    ParkingFacility ||--o{ PredictionRecord : has
    ParkingFacility {
        int facility_id PK
        string name
        int capacity
    }
    OccupancyRecord {
        int record_id PK
        int facility_id FK
        datetime timestamp
        int occupied_spaces
    }
    PredictionRecord {
        int prediction_id PK
        int facility_id FK
        datetime target_time
        float predicted_occupancy
        string model_version
        datetime created_at
    }
```

## ⚡ Quick Start

<details open>
<summary><b>🧪 Run the numerical engine tests</b></summary>
<br/>

The engine needs only Python. Tests need pytest.

```bash
pip install pytest
python -m pytest
```

</details>

<details>
<summary><b>🚀 Start the API (once main.py is in place)</b></summary>
<br/>

```bash
pip install "fastapi[standard]"
fastapi dev main.py
```

Interactive docs: `http://127.0.0.1:8000/docs`

</details>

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



## 📁 Layout

```text
.
├── na_engine.py        # numerical methods, plain Python
├── test_na_engine.py   # tests with hand-checked expected values
└── main.py             # FastAPI endpoints
```

## 👥 Team

| Name | Enrollment |
|:--|:--:|
| Jawad Ul Hassan | `02-131232-069` |
| Salman Khan | `02-131232-121` |
| Safwan Marwat | `02-131232-051` |
| Ifrahim Yousuf | `02-131232-018` |

**Course Instructor:** Engr. Adnan Ur Rehman  
**Lab Instructor:** Engr. Hashim Raza

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0ea5e9,100:0f172a&height=130&section=footer&animation=twinkling" width="100%" alt="footer"/>

</div>
