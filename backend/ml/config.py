"""Configuration for SmartPark's trained occupancy forecasting model."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
MODEL_DIR = BACKEND_DIR / "model"
MODEL_PATH = MODEL_DIR / "smartpark_model.joblib"
METADATA_PATH = MODEL_DIR / "smartpark_model_meta.json"

MODEL_FILENAME = "smartpark_model.joblib"
METADATA_FILENAME = "smartpark_model_meta.json"

# These names and their order must match the trained pipeline.
FEATURES = [
    "fac",
    "rate_now",
    "delta",
    "h",
    "tod",
    "dow",
]

FORECAST_STEP_MINUTES = 30

load_dotenv(BACKEND_DIR / ".env", override=False)

# Replace this with your actual Hugging Face username.
_DEFAULT_HF_REPO_ID = (
    "YOUR_HUGGING_FACE_USERNAME/smartpark-model"
)

HUGGINGFACE_REPO_ID = (
    os.getenv("HUGGINGFACE_REPO_ID", "").strip()
    or _DEFAULT_HF_REPO_ID
)

HUGGINGFACE_REVISION = (
    os.getenv("HUGGINGFACE_REVISION", "").strip()
    or "main"
)

# Optional: only needed for private repositories.
HF_TOKEN = (
    os.getenv("HF_TOKEN", "").strip()
    or os.getenv("HUGGINGFACE_TOKEN", "").strip()
    or None
)

MODEL_DIR.mkdir(parents=True, exist_ok=True)