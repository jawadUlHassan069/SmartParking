"""Load the SmartPark model locally or download it from Hugging Face."""

from __future__ import annotations

import json
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn

from huggingface_hub import hf_hub_download

from ml.config import (
    FEATURES,
    FORECAST_STEP_MINUTES,
    HF_TOKEN,
    HUGGINGFACE_REPO_ID,
    HUGGINGFACE_REVISION,
    METADATA_FILENAME,
    MODEL_FILENAME,
    MODEL_DIR,
)


def _is_configured_repo_id(repo_id: str) -> bool:
    """Check whether the Hugging Face repository ID is configured."""
    return (
        bool(repo_id)
        and not repo_id.startswith(
            "YOUR_HUGGING_FACE_USERNAME/"
        )
    )


def _ensure_artifact(
    *,
    filename: str,
    local_path: Path,
    model_dir: Path,
) -> Path:
    """Return the local artifact, downloading it if missing."""

    # Use the local artifact when already available.
    if local_path.is_file() and local_path.stat().st_size > 0:
        return local_path

    if not _is_configured_repo_id(HUGGINGFACE_REPO_ID):
        raise RuntimeError(
            "SmartPark model is missing locally and the "
            "Hugging Face repository has not been configured. "
            "Set HUGGINGFACE_REPO_ID in backend/ml/config.py."
        )

    model_dir.mkdir(parents=True, exist_ok=True)

    try:
        downloaded_path = hf_hub_download(
            repo_id=HUGGINGFACE_REPO_ID,
            filename=filename,
            repo_type="model",
            revision=HUGGINGFACE_REVISION,
            token=HF_TOKEN,
            local_dir=str(model_dir),
        )

    except Exception as exc:
        visibility_hint = (
            "The repository must be public, or HF_TOKEN "
            "must have read access."
            if HF_TOKEN is None
            else "Check that HF_TOKEN has read access."
        )

        raise RuntimeError(
            f"Could not download '{filename}' from "
            f"Hugging Face repository '{HUGGINGFACE_REPO_ID}'. "
            f"{visibility_hint} Original error: {exc}"
        ) from exc

    resolved_path = Path(downloaded_path)

    if (
        not resolved_path.is_file()
        or resolved_path.stat().st_size == 0
    ):
        raise RuntimeError(
            f"Downloaded file '{filename}' could not be "
            f"found at {resolved_path}"
        )

    return resolved_path


class ForecastModel:
    """Wrapper around the exported scikit-learn pipeline."""

    def __init__(
        self,
        pipeline: Any,
        metadata: dict[str, Any],
        model_path: Path,
    ):
        self.pipeline = pipeline
        self.metadata = metadata
        self.model_path = model_path

        self.facilities = set(
            metadata.get("facilities", [])
        )

        self.min_tod_minute = float(
            metadata["min_tod_minute"]
        )

        self.max_tod_minute = float(
            metadata["max_tod_minute"]
        )

        self.max_horizon_minutes = float(
            metadata["max_horizon_minutes"]
        )

    @classmethod
    def load(
        cls,
        model_dir: str | Path | None = None,
    ) -> "ForecastModel":
        """Load model locally or download missing files from HF."""

        directory = (
            Path(model_dir)
            if model_dir is not None
            else MODEL_DIR
        )

        directory = directory.resolve()
        directory.mkdir(parents=True, exist_ok=True)

        # Download model if it is not available locally.
        model_path = _ensure_artifact(
            filename=MODEL_FILENAME,
            local_path=directory / MODEL_FILENAME,
            model_dir=directory,
        )

        # Download metadata if it is not available locally.
        metadata_path = _ensure_artifact(
            filename=METADATA_FILENAME,
            local_path=directory / METADATA_FILENAME,
            model_dir=directory,
        )

        try:
            with metadata_path.open(
                "r",
                encoding="utf-8",
            ) as file:
                metadata = json.load(file)

        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Could not read model metadata: {metadata_path}"
            ) from exc

        # Validate feature order.
        metadata_features = metadata.get("features")

        if metadata_features != FEATURES:
            raise ValueError(
                "Model feature mismatch. "
                f"Expected {FEATURES}, "
                f"received {metadata_features}."
            )

        required_metadata = [
            "facilities",
            "min_tod_minute",
            "max_tod_minute",
            "max_horizon_minutes",
            "sklearn_version",
        ]

        missing_keys = [
            key for key in required_metadata
            if key not in metadata
        ]

        if missing_keys:
            raise ValueError(
                "Model metadata is missing: "
                + ", ".join(missing_keys)
            )

        # Check scikit-learn training version.
        trained_version = str(
            metadata["sklearn_version"]
        )

        if trained_version != sklearn.__version__:
            warnings.warn(
                "Model training scikit-learn version: "
                f"{trained_version}; current version: "
                f"{sklearn.__version__}. "
                "Loading may fail or behave differently.",
                RuntimeWarning,
                stacklevel=2,
            )

        try:
            pipeline = joblib.load(model_path)

        except Exception as exc:
            raise RuntimeError(
                f"Could not load model: {model_path}. "
                "Check the artifact and package versions."
            ) from exc

        if not callable(
            getattr(pipeline, "predict", None)
        ):
            raise TypeError(
                "Downloaded artifact does not expose predict(). "
                "Expected a scikit-learn Pipeline."
            )

        return cls(
            pipeline=pipeline,
            metadata=metadata,
            model_path=model_path,
        )

    @staticmethod
    def _minutes_since_midnight(
        timestamp: datetime,
    ) -> float:

        return (
            timestamp.hour * 60
            + timestamp.minute
            + timestamp.second / 60.0
            + timestamp.microsecond / 60_000_000.0
        )

    def curve(
        self,
        facility_id: str,
        cap: float,
        rate_now: float,
        delta: float,
        last_ts: datetime,
    ) -> tuple[list[float], list[float]]:
        """Return future forecast offsets and occupied spaces."""

        facility_code = str(facility_id)

        if facility_code not in self.facilities:
            raise ValueError(
                f"Unknown facility code: {facility_code}"
            )

        capacity = float(cap)
        current_rate = float(rate_now)
        current_delta = float(delta)

        if not np.isfinite(capacity) or capacity <= 0:
            raise ValueError("Capacity must be positive.")

        if (
            not np.isfinite(current_rate)
            or not 0.0 <= current_rate <= 1.0
        ):
            raise ValueError(
                "rate_now must be between 0 and 1."
            )

        if not np.isfinite(current_delta):
            raise ValueError("delta must be finite.")

        if not isinstance(last_ts, datetime):
            raise TypeError("last_ts must be a datetime.")

        # Preserve the local wall-clock time for the dataset.
        anchor_ts = (
            last_ts.replace(tzinfo=None)
            if last_ts.tzinfo
            else last_ts
        )

        anchor_tod = self._minutes_since_midnight(
            anchor_ts
        )

        if (
            anchor_tod < self.min_tod_minute
            or anchor_tod > self.max_tod_minute
        ):
            raise ValueError(
                f"Anchor time {anchor_ts:%H:%M:%S} is "
                "outside the model's training hours."
            )

        available_until_close = max(
            0.0,
            self.max_tod_minute - anchor_tod,
        )

        forecast_end = min(
            self.max_horizon_minutes,
            available_until_close,
        )

        # Point zero is always the observed anchor occupancy.
        minutes = [0.0]

        if forecast_end <= 0:
            return minutes, [current_rate * capacity]

        step = float(FORECAST_STEP_MINUTES)

        if step <= 0:
            raise ValueError(
                "FORECAST_STEP_MINUTES must be positive."
            )

        next_minute = step

        while next_minute < forecast_end - 1e-9:
            minutes.append(float(next_minute))
            next_minute += step

        # Include the final valid point when it is not aligned
        # with the 30-minute prediction grid.
        if forecast_end - minutes[-1] > 1e-6:
            minutes.append(float(forecast_end))

        rows = []

        for horizon in minutes[1:]:
            target_ts = anchor_ts + timedelta(
                minutes=horizon
            )

            rows.append({
                "fac": facility_code,
                "rate_now": current_rate,
                "delta": current_delta,
                "h": float(horizon),
                "tod": self._minutes_since_midnight(
                    target_ts
                ),
                "dow": int(target_ts.weekday()),
            })

        if not rows:
            return minutes, [current_rate * capacity]

        # The DataFrame columns must match training exactly.
        feature_frame = pd.DataFrame(
            rows,
            columns=FEATURES,
        )

        predicted_rates = np.asarray(
            self.pipeline.predict(feature_frame),
            dtype=float,
        )

        if (
            predicted_rates.ndim != 1
            or len(predicted_rates) != len(rows)
        ):
            raise RuntimeError(
                "Unexpected model prediction shape."
            )

        if not np.all(np.isfinite(predicted_rates)):
            raise RuntimeError(
                "Model returned NaN or infinite predictions."
            )

        # Predictions are occupancy fractions.
        predicted_rates = np.clip(
            predicted_rates,
            0.0,
            1.0,
        )

        # Convert occupancy fractions back into parking spaces.
        spaces = [current_rate * capacity]

        spaces.extend(
            (predicted_rates * capacity).astype(float).tolist()
        )

        return minutes, spaces