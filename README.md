# 🎵 Spotify Track Churn Predictor

A machine learning project that predicts whether a song has **churned** from your active Spotify listening rotation — meaning it was once a top track but no longer appears in your recent listening history.

Built as a final project for an Introduction to Data Science course.

---

## What is "churn" here?

A track is considered **churned** if it appeared in your **medium-term or long-term top tracks** but does **not** appear in either your **short-term top tracks** or **recently played** tracks. In other words: you used to love it, but you don't really listen to it anymore.

---

## Project structure

```
final_project/
├── app/
│   ├── main.py                          # Flask app (dashboard + /predict endpoint)
│   ├── features/
│   │   ├── selected_features.json       # Final features chosen by selection pipeline
│   │   └── feature_selection_comparison.csv
│   ├── services/
│   │   └── spotify_snapshot_collector.py  # Pulls data from Spotify API
│   ├── auth/
│   │   └── spotify_auth.js              # OAuth 2.0 authorization flow (Node.js)
│   └── templates/
│       └── index.html                   # Dashboard UI
├── data/
│   ├── raw/                             # JSON snapshots from Spotify API
│   └── processed/                       # Cleaned CSVs used by the model
├── models/
│   ├── knn_churn_pipeline.pkl           # Trained KNN pipeline (imputer + scaler + KNN)
│   ├── knn_metrics.json                 # Test set metrics
│   ├── knn_model_metadata.json          # Hyperparameters and feature config
│   └── knn_test_predictions.csv        # Predictions on held-out test set
├── notebooks/
│   ├── spotify_eda_processing_01.ipynb  # Data loading, cleaning, EDA, feature engineering
│   ├── feature_selection_02.ipynb       # ANOVA, RFE, Decision Tree, Random Forest selection
│   └── knn_model_training.ipynb         # Model training, grid search, evaluation
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## Pipeline overview

```
Spotify API
    │
    ▼
spotify_snapshot_collector.py  →  data/raw/spotify_snapshot_*/
    │
    ▼
spotify_eda_processing_01.ipynb  →  data/processed/tracks_behavior_features_master.csv
    │
    ▼
feature_selection_02.ipynb  →  app/features/selected_features.json
    │
    ▼
knn_model_training.ipynb  →  models/knn_churn_pipeline.pkl
    │
    ▼
Flask app (app/main.py)  →  http://localhost:8000
```

---

## Quickstart

### Option A — Docker (recommended)

Make sure **Docker Desktop is open and running**, then:

```bash
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

> **Note:** Docker mounts `data/processed/`, `models/`, and `app/features/` as read-only volumes, so you need to run the notebooks first to generate those files before building the container.

### Option B — Local (virtualenv)

```bash
# From the project root
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run the app
python3 -m flask --app app.main run --host=0.0.0.0 --port=8000 --debug
```

---

## Setup from scratch (collecting your own data)

> **Note for the Evaluator / Professor:**
> 
> All of my personal Spotify data used for this project has already been extracted and included in the repository inside the `data/raw/` folder. **You do not need to use your own Spotify API key, nor do you need to perform the OAuth setup or run the data collection scripts.** You can safely skip directly to running the notebooks or starting the dashboard app!

### 1. Create a Spotify app

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and create a new app
2. Set the redirect URI to `http://127.0.0.1:8888/callback`
3. Copy your **Client ID** and **Client Secret**

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env`:

```env
Sportify_client_ID=your_client_id_here
client_secret=your_client_secret_here
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8888/callback
```

### 3. Authenticate with Spotify (OAuth)

The auth flow uses Node.js:

```bash
npm install
node app/auth/spotify_auth.js
```

Visit [http://127.0.0.1:8888](http://127.0.0.1:8888), log in with Spotify, and authorize the app. This saves your tokens to `data/raw/spotify_tokens.json`.

**Required Spotify scopes:**
- `user-library-read`
- `user-top-read`
- `user-read-recently-played`
- `playlist-read-private`
- `playlist-read-collaborative`

### 4. Collect your Spotify snapshot

```bash
python3 app/services/spotify_snapshot_collector.py
```

This saves JSON files to `data/raw/spotify_snapshot_<timestamp>/`.

### 5. Run the notebooks in order

```
notebooks/spotify_eda_processing_01.ipynb   # EDA, cleaning, feature engineering
notebooks/feature_selection_02.ipynb         # Feature selection
notebooks/knn_model_training.ipynb           # Train and evaluate the model
```

### 6. Start the app

```bash
docker compose up --build
# or
python3 -m flask --app app.main run --host=0.0.0.0 --port=8000 --debug
```

---

## API endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET`  | `/`      | Dashboard — shows all tracks sorted by churn probability |
| `POST` | `/predict` | Predict churn for a specific track |
| `GET`  | `/songs` | List tracks, filterable by status and search query |
| `GET`  | `/health` | Check that all model artifacts are loaded |

### `/predict` example

```bash
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"track_name": "Bohemian Rhapsody"}'
```

```json
{
  "churned": true,
  "churn_probability": 0.871,
  "matched_track": {
    "track_name": "Bohemian Rhapsody",
    "artist": "Queen",
    "status": "churned"
  },
  "selected_features": {
    "is_in_top_medium_term": 0.0,
    "rank_score_medium_term": 0.0,
    "rank_score_change_long_to_medium": -0.42,
    "historical_rank_score_mean": 0.61,
    "album_release_age_years": 48.3,
    "historical_rank_score_min": 0.42
  }
}
```

You can also predict by `track_id` or pass feature values manually:

```bash
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{
    "track_id": "7tFiyTwD0nx5a1eklYtX2J",
    "features": {
      "is_in_top_medium_term": 1,
      "rank_score_medium_term": 0.88
    }
  }'
```

---

## Model

| Detail | Value |
|--------|-------|
| Algorithm | K-Nearest Neighbors |
| Distance metric | Euclidean |
| Neighbors (k) | 31 |
| Weights | Uniform |
| Preprocessing | Median imputation → StandardScaler |

### Features used

Selected by consensus across ANOVA F-test, RFE with Logistic Regression, Decision Tree, and Random Forest importance — keeping features chosen by at least 2 of 4 methods.

| Feature | What it captures |
|---------|-----------------|
| `is_in_top_medium_term` | Whether the track is currently in 6-month top tracks |
| `rank_score_medium_term` | Normalized rank quality in medium-term (0–1) |
| `rank_score_change_long_to_medium` | Trend: is the song rising or falling over time? |
| `historical_rank_score_mean` | Average engagement across long + medium term |
| `historical_rank_score_min` | Worst historical rank score (floor of engagement) |
| `album_release_age_years` | How old the album is (older → more likely churned) |

### Test set results

| Metric | Score |
|--------|-------|
| Accuracy | 90.1% |
| Precision | 91.1% |
| Recall | **98.6%** |
| F1 Score | 94.7% |
| ROC AUC | 0.890 |

The high recall (98.6%) means the model catches almost all churned songs. Full metrics: `models/knn_metrics.json`.

---

## 📊 Exploratory Data Analysis & Model Interpretation

To better understand what makes a track churn and explain our model's performance, we generated visualizations based on our dataset and training results (all available in the `reports/figures/` directory).

### 1. Data Distribution
The dataset is naturally imbalanced. Since users accumulate many past favorites over time while only having a limited set of current favorites (active tracks), the majority of tracks in the dataset are classified as "Churned".
![Track Churn Distribution](reports/figures/churn_distribution_improved.png)

### 2. Feature Analysis & Selection
While evaluating track metadata, obvious variables like track duration and global popularity did not provide a clean decision boundary for churn:
![Popularity vs Duration](reports/figures/popularity_vs_duration_improved.png)

To find the true predictors, we evaluated feature importance across multiple algorithms (ANOVA F-test, Random Forest, Decision Tree, Logistic Regression RFE). The consensus showed that historical engagement metrics (especially **medium-term rank scores**, the **change in rank over time**, and the **album's release age**) are by far the best indicators of a track churning.
![Feature Agreement Across Methods](reports/figures/feature_selection_method_agreement.png)

### 3. Model Evaluation (KNN)

**Confusion Matrix**
Our model prioritizes catching churned tracks, successfully identifying almost all of them (1058 True Positives vs. 15 False Negatives). However, it occasionally misclassifies active tracks as churned (104 False Positives). This behavior reflects how older active tracks begin to statistically mirror the behavior of churned ones right before they drop off the rotation.
![KNN Confusion Matrix](reports/figures/knn_confusion_matrix.png)

**ROC Curve**
Having an Area Under the Curve (AUC) of 0.89, the model has a very strong ability to distinguish between active and churned tracks.
![KNN ROC Curve](reports/figures/knn_roc_curve.png)

---

## Requirements

- Python 3.11+
- Node.js (only for the initial OAuth flow)
- Docker Desktop (for containerized deployment)

Python dependencies are in `requirements.txt`:
`Flask`, `gunicorn`, `scikit-learn`, `pandas`, `numpy`, `joblib`, `httpx`, `requests`, `python-dotenv`

---

## Limitations

- **Single account only** — trained on one user's listening history; may not generalize
- **Static snapshot** — not a live stream; model doesn't update automatically
- **50-track API limit** — Spotify caps top tracks and recently played at 50 per endpoint
- **Binary churn definition** — doesn't capture gradual disengagement or seasonal listeners

---

## License

MIT
