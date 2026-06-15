from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from flask import Flask, jsonify, render_template, request


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FEATURES_PATH = PROJECT_ROOT / "app" / "features" / "selected_features.json"
MODEL_PATH = PROJECT_ROOT / "models" / "knn_churn_pipeline.pkl"
TRACKS_PATH = PROJECT_ROOT / "data" / "processed" / "tracks_behavior_features_master.csv"
METRICS_PATH = PROJECT_ROOT / "models" / "knn_metrics.json"

TARGET_COLUMN = "track_churned"

app = Flask(__name__)


def _safe_float(value: Any, default: float | None = None) -> float | None:
    """Convert model/data values into JSON-safe floats."""
    if value is None:
        return default

    try:
        number = float(value)
    except (TypeError, ValueError):
        return default

    if np.isnan(number) or np.isinf(number):
        return default

    return number


def _safe_int(value: Any, default: int = 0) -> int:
    number = _safe_float(value)
    if number is None:
        return default
    return int(number)


def _load_json(path: Path, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.exists():
        return fallback or {}

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


@lru_cache(maxsize=1)
def load_feature_config() -> dict[str, Any]:
    config = _load_json(FEATURES_PATH)

    if not config.get("selected_features"):
        raise FileNotFoundError(
            "Missing selected features. Run the feature selection notebook first."
        )

    return config


@lru_cache(maxsize=1)
def load_model():
    if not MODEL_PATH.exists():
        raise FileNotFoundError("Missing KNN model. Run the training notebook first.")

    return joblib.load(MODEL_PATH)


@lru_cache(maxsize=1)
def load_metrics() -> dict[str, Any]:
    return _load_json(METRICS_PATH, fallback={})


@lru_cache(maxsize=1)
def load_tracks() -> pd.DataFrame:
    """Load the processed Spotify behavior table and attach model predictions."""
    if not TRACKS_PATH.exists():
        raise FileNotFoundError(
            "Missing processed tracks dataset. Run the EDA processing notebook first."
        )

    feature_config = load_feature_config()
    selected_features = feature_config["selected_features"]
    model = load_model()

    tracks = pd.read_csv(TRACKS_PATH)
    tracks = add_runtime_features(tracks)

    for column in selected_features:
        if column not in tracks.columns:
            raise ValueError(f"Missing feature column in tracks dataset: {column}")

        tracks[column] = pd.to_numeric(tracks[column], errors="coerce")

    feature_frame = tracks[selected_features].copy()
    tracks["churn_probability"] = model.predict_proba(feature_frame)[:, 1]
    tracks["predicted_churned"] = model.predict(feature_frame).astype(int)

    tracks["status"] = np.where(tracks[TARGET_COLUMN] == 1, "churned", "active")
    tracks["status_label"] = np.where(tracks[TARGET_COLUMN] == 1, "Churned", "Active")

    return tracks


def add_runtime_features(tracks: pd.DataFrame) -> pd.DataFrame:
    """Regenerate derived features that may exist only in the selection dataset."""
    tracks = tracks.copy()

    for column in ["rank_score_medium_term", "rank_score_long_term"]:
        if column not in tracks.columns:
            tracks[column] = 0.0

        tracks[column] = pd.to_numeric(tracks[column], errors="coerce").fillna(0.0)

    if "historical_rank_score_mean" not in tracks.columns:
        tracks["historical_rank_score_mean"] = tracks[
            ["rank_score_medium_term", "rank_score_long_term"]
        ].mean(axis=1)

    if "historical_rank_score_min" not in tracks.columns:
        tracks["historical_rank_score_min"] = tracks[
            ["rank_score_medium_term", "rank_score_long_term"]
        ].min(axis=1)

    if "historical_rank_score_max" not in tracks.columns:
        tracks["historical_rank_score_max"] = tracks[
            ["rank_score_medium_term", "rank_score_long_term"]
        ].max(axis=1)

    if "rank_score_change_long_to_medium" not in tracks.columns:
        tracks["rank_score_change_long_to_medium"] = (
            tracks["rank_score_medium_term"] - tracks["rank_score_long_term"]
        )

    if "artist_historical_top_strength" not in tracks.columns:
        tracks["artist_historical_top_strength"] = (
            pd.to_numeric(
                tracks.get("primary_artist_in_top_medium_term", 0),
                errors="coerce",
            ).fillna(0)
            + pd.to_numeric(
                tracks.get("primary_artist_in_top_long_term", 0),
                errors="coerce",
            ).fillna(0)
        )

    return tracks


def feature_defaults() -> dict[str, float]:
    tracks = load_tracks()
    selected_features = load_feature_config()["selected_features"]

    defaults = {}

    for feature in selected_features:
        defaults[feature] = float(pd.to_numeric(tracks[feature], errors="coerce").median())

    return defaults


def find_track(payload: dict[str, Any]) -> pd.Series | None:
    """Find a local snapshot track by id or by partial song/artist query."""
    tracks = load_tracks()

    track_id = str(payload.get("track_id", "")).strip()
    query = str(payload.get("track_name") or payload.get("query") or "").strip().lower()

    if track_id:
        matches = tracks[tracks["track_id"] == track_id]

        if not matches.empty:
            return matches.iloc[0]

    if not query:
        return None

    searchable = (
        tracks["track_name"].fillna("").str.lower()
        + " "
        + tracks["primary_artist_name"].fillna("").str.lower()
    )

    exact = tracks[searchable == query]
    if not exact.empty:
        return exact.iloc[0]

    contains = tracks[searchable.str.contains(query, regex=False, na=False)]
    if not contains.empty:
        return contains.sort_values("churn_probability", ascending=False).iloc[0]

    return None


def make_feature_frame(payload: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series | None]:
    selected_features = load_feature_config()["selected_features"]
    defaults = feature_defaults()
    matched_track = find_track(payload)

    values: dict[str, float] = {}

    for feature in selected_features:
        if matched_track is not None and feature in matched_track:
            values[feature] = _safe_float(matched_track[feature], defaults[feature])
        else:
            values[feature] = defaults[feature]

    submitted_features = payload.get("features", payload)

    for feature in selected_features:
        if feature in submitted_features and submitted_features[feature] not in ("", None):
            values[feature] = _safe_float(submitted_features[feature], defaults[feature])

    return pd.DataFrame([values], columns=selected_features), matched_track


def format_track(row: pd.Series) -> dict[str, Any]:
    """Prepare one track row for templates and JSON responses."""
    return {
        "track_id": row.get("track_id"),
        "track_name": row.get("track_name") or "Unknown track",
        "artist": row.get("primary_artist_name") or "Unknown artist",
        "album": row.get("album_name") or "Unknown album",
        "status": row.get("status"),
        "status_label": row.get("status_label"),
        "actual_churned": bool(_safe_int(row.get(TARGET_COLUMN))),
        "predicted_churned": bool(_safe_int(row.get("predicted_churned"))),
        "churn_probability": _safe_float(row.get("churn_probability"), 0.0),
        "popularity": _safe_int(row.get("popularity")),
        "duration_minutes": _safe_float(row.get("duration_minutes"), 0.0),
        "album_release_age_years": _safe_float(row.get("album_release_age_years"), 0.0),
        "is_saved": bool(_safe_int(row.get("is_saved"))),
        "recently_played_count": _safe_int(row.get("recently_played_count")),
        "is_in_top_long_term": bool(_safe_int(row.get("is_in_top_long_term"))),
        "is_in_top_medium_term": bool(_safe_int(row.get("is_in_top_medium_term"))),
        "is_in_top_short_term": bool(_safe_int(row.get("is_in_top_short_term"))),
        "is_in_recently_played": bool(_safe_int(row.get("is_in_recently_played"))),
        "rank_long_term": _safe_float(row.get("rank_long_term")),
        "rank_medium_term": _safe_float(row.get("rank_medium_term")),
        "rank_short_term": _safe_float(row.get("rank_short_term")),
    }


def dashboard_summary() -> dict[str, Any]:
    tracks = load_tracks()
    metrics = load_metrics()

    total = len(tracks)
    churned = int((tracks[TARGET_COLUMN] == 1).sum())
    active = total - churned

    source_counts = {
        "Long term": int(tracks["is_in_top_long_term"].sum()),
        "Medium term": int(tracks["is_in_top_medium_term"].sum()),
        "Short term": int(tracks["is_in_top_short_term"].sum()),
        "Recent": int(tracks["is_in_recently_played"].sum()),
        "Saved": int(tracks["is_saved"].sum()),
    }

    max_source_count = max(source_counts.values()) if source_counts else 1

    return {
        "total_tracks": total,
        "active_tracks": active,
        "churned_tracks": churned,
        "churn_rate": churned / total if total else 0,
        "metrics": metrics,
        "source_counts": source_counts,
        "max_source_count": max_source_count,
        "model_path": str(MODEL_PATH.relative_to(PROJECT_ROOT)),
        "features_path": str(FEATURES_PATH.relative_to(PROJECT_ROOT)),
    }


@app.get("/")
def index():
    try:
        tracks = load_tracks()
        selected_features = load_feature_config()["selected_features"]
        defaults = feature_defaults()
        summary = dashboard_summary()
    except Exception as error:  # noqa: BLE001 - show setup errors in the UI.
        return render_template("setup_error.html", error=str(error)), 500

    table_tracks = tracks.sort_values(
        ["track_churned", "churn_probability"],
        ascending=[False, False],
    )

    song_options = (
        tracks[["track_id", "track_name", "primary_artist_name"]]
        .fillna("")
        .sort_values("track_name")
        .to_dict(orient="records")
    )

    return render_template(
        "index.html",
        summary=summary,
        selected_features=selected_features,
        feature_defaults=defaults,
        song_options=song_options,
        tracks=[format_track(row) for _, row in table_tracks.iterrows()],
    )


@app.get("/health")
def health():
    checks = {
        "selected_features": FEATURES_PATH.exists(),
        "model": MODEL_PATH.exists(),
        "tracks": TRACKS_PATH.exists(),
    }

    return jsonify(
        {
            "status": "ok" if all(checks.values()) else "missing_artifacts",
            "checks": checks,
        }
    )


@app.get("/songs")
def songs():
    tracks = load_tracks()
    status = request.args.get("status", "all")
    query = request.args.get("q", "").strip().lower()
    limit = min(_safe_int(request.args.get("limit"), 200), 1000)

    filtered = tracks.copy()

    if status in {"active", "churned"}:
        filtered = filtered[filtered["status"] == status]

    if query:
        searchable = (
            filtered["track_name"].fillna("").str.lower()
            + " "
            + filtered["primary_artist_name"].fillna("").str.lower()
        )
        filtered = filtered[searchable.str.contains(query, regex=False, na=False)]

    filtered = filtered.sort_values("churn_probability", ascending=False).head(limit)

    return jsonify([format_track(row) for _, row in filtered.iterrows()])


@app.post("/predict")
def predict():
    payload = request.get_json(silent=True) or request.form.to_dict()

    try:
        feature_frame, matched_track = make_feature_frame(payload)
        model = load_model()

        probability = float(model.predict_proba(feature_frame)[0, 1])
        prediction = int(model.predict(feature_frame)[0])

        response = {
            "churned": bool(prediction),
            "churn_probability": probability,
            "selected_features": feature_frame.iloc[0].to_dict(),
            "matched_track": format_track(matched_track) if matched_track is not None else None,
        }

        return jsonify(response)
    except Exception as error:  # noqa: BLE001 - API should return JSON errors.
        return jsonify({"error": str(error)}), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
