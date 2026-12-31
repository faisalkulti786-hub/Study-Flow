# StudyFlow Pro — AI-Based Student Performance Prediction & Personalized Learning

End-to-end learning intelligence system: **Predict → Cluster → Recommend → Alert**.

## Implemented Blueprint Scope
1. **Student Registration & Academic Data Collection**: Role-based JWT auth (`student` / `mentor`), academic profile intake (program, semester, attendance %, study hours, exam date, past failures), single & bulk CSV learner import, and assessment logging.
2. **Data Preprocessing, EDA & Feature Selection**: Leakage-free `ColumnTransformer` preprocessing, Exploratory Data Analysis (`/api/eda`) with grade distributions and feature correlation/selection signals, and automatic schema mapping for both **UCI Student Performance** and **Kaggle Education CSV** datasets.
3. **ML Core**: Decision Tree, Random Forest, and XGBoost (expected exam score regression + at-risk classification) plus K-Means learning profile clustering and 2D PCA projection (`/api/predict`, `/api/model-lab`, `/api/campus/<sid>`, `/api/batch`, `/api/retrain`).
4. **Weak Subject Detection & Explainable Resource Recommendations**: Exam-urgency and trend-weighted weak topic detection, explainable resource ranking (`match_score` + `match_reason`) across 40 curated references, and refreshable 7-day spaced-repetition improvement plans (`/api/recommend/<sid>`, `/api/tasks/<sid>`).
5. **Student Dashboard & Teacher Analytics**: Predicted exam scores, risk badges, cohort K-Means profile distribution, Focus Studio Pomodoro timer (dark & light themes), PDF improvement reports, and formula-safe CSV cohort exports.
6. **Automated Email Intervention Loop & Guardrails**: Real SMTP delivery (via `SMTP_*` env vars) with safe local HTML preview fallback, all 5 templates (`onboarding` with clickable verification link, `at_risk`, `weekly_digest`, `post_test` auto re-evaluation, `reminder`, and `batch_summary`), 7-day non-spam cooldown, field-level record encryption at rest (`enc:v1`), and SQLite (WAL) / PostgreSQL (`DATABASE_URL`) support.

## Run Locally
### macOS
```bash
bash Start.command
```
Open http://127.0.0.1:8765. Terminal displays the derived local mentor setup code (independent of the JWT signing key).

### Windows / Linux / VS Code
- **Windows**: Install Python 3.11 and double-click `run.bat`.
- **Linux**:
  ```bash
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -r StudyFlow/requirements.txt
  python StudyFlow/app.py
  ```
- **API Docs**: http://127.0.0.1:8765/apidocs (OpenAPI 3.0.3 Swagger UI).

## Optional External Services (see `.env.example`)
- **PostgreSQL**: Install `psycopg2-binary` and set `DATABASE_URL=postgresql://...` (defaults to local SQLite in WAL mode if unset).
- **Live SMTP Email**: Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` (defaults to safe local HTML preview mode if unset). Set `ENABLE_EMAIL_SCHEDULER=1` for daily background digest runs.
- **Kaggle Education Datasets**: Download any Kaggle education CSV (e.g. *Students Performance in Exams* or *Student Performance Factors*) and upload it in **Model Lab → UCI / Kaggle Education CSV retraining**.

## Retraining & Verification
From inside `StudyFlow/`:
```bash
python -m ml.train        # Refit UCI mat & por artifacts with EDA & distinct cluster labels
python verify_models.py   # Verify held-out predictions against stored metrics
python tests.py           # Full regression suite on a disposable DB
```

## Public Demo on Vercel
Root [app.py](app.py) launches with `STUDYFLOW_PUBLIC_DEMO=1` using an ephemeral read-only SQLite database, fictional learners, and an explicit read/predict allowlist.

Dataset: Paulo Cortez, Student Performance (2008), UCI Machine Learning Repository. https://doi.org/10.24432/C5TG7T (CC BY 4.0).
