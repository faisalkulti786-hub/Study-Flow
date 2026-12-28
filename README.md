# StudyFlow Pro — local learning intelligence

## Run on Mac
1. Extract StudyFlow-Pro.zip into a new folder (do not overwrite original StudyFlow).
2. Open Terminal in StudyFlow-Pro and run `bash Start.command`.
3. Open http://127.0.0.1:8765. Choose Student or Mentor demo. Terminal displays a private local mentor setup code. For local mentor access, select Create account, role mentor, a unique email/password and that code; click Verify locally, then sign in. The demo account only shows sample profiles.

Mac startup can reuse an existing StudyFlow Python environment if compatible. Otherwise it creates a virtual environment and installs requirements. Python 3.9–3.12 (3.11 recommended), internet for first installation, and XGBoost's OpenMP runtime are required. On macOS, install libomp with Homebrew if XGBoost reports a missing libomp library.

## Windows / Linux / VS Code
Windows: install Python 3.11, extract, double-click run.bat; browser opens. Visual Studio solution and Python project remain available. VS Code: select the virtual environment interpreter and run existing launch config.
Linux: python3 -m venv .venv; . .venv/bin/activate; pip install -r StudyFlow/requirements.txt; python StudyFlow/app.py.
Use Ctrl+C to stop. Port 8765. Browser auto-opens only when AUTO_OPEN_BROWSER=1. PORT can override. App binds loopback by default.
API docs http://127.0.0.1:8765/apidocs (local Swagger UI, route schema with representative request examples). Use Authorize with JWT from /api/demo or /api/login.

## Deploy the public demo to Vercel

Import this repository in Vercel with the repository root as the Root Directory and Flask as the framework. The root `app.py` starts a public demo with fictional student records. Visitors can explore both dashboards, use the focus timer, and try the trained predictors. The hosted demo uses read-only records and does not accept account registration, personal data, or uploads.

## ML
Original UCI CSVs only used for initial fit. Run from the inner StudyFlow directory:
    python -m ml.train
Two independent 80/20 stratified splits, train-fold preprocessing/CV, Decision Tree, Random Forest, XGBoost; three-fold depth grid searches. K-Means selects k with silhouette, and PCA is fit on training rows. Artifacts include .joblib bundles and individual models, scaler/encoder, metrics, importance, profiles. G1/G2 are 0–20; absences timing is uncertain in the original data, and should not be used as an early-term model without separate validation. Risk = G3 below 10; class score is not calibrated. Counterfactual replacement explanations are nonadditive, not SHAP or causes. See Model Lab for exact scores and G2 baseline.
Custom CSV requires UCI-compatible input columns and G3 labels; limited aliases accepted; no arbitrary Kaggle mapping. At least 80 records and 12 in each class. Retraining from a verified local mentor is a background job, stored separately under Custom. It does not replace the original models automatically. Never load untrusted joblib files.
Campus uses UCI transfer only for a selected subject with two assessment grades and recorded weekly study hours/failures. The report distinguishes exploratory estimates from observed assessment means. No campus-labelled training data, so campus predictions, probabilities and clusters are NOT independently validated. Use for supportive demo only, not grading, discipline or eligibility.

## Data and features
The original private database was migrated locally and preserved. Git ignores local databases and credentials. Fresh clones initialize fictional demo profiles. Keep personal databases private. Future startup creates a local signing secret next to DB; do not share it. Study tasks persist in SQLite; demo cohort records shared within the local demo instance. Auth uses password hashing, JWTs, basic role checks and local verification. Do not deploy publicly as-is. API validates scores and dates. CSV import supports named headers with preview/confirm. PDF/CSV downloads, 40 reference entries, study plans, model charts and UCI counterfactual explanations work through APIs. Email is a safe HTML preview/audit log with cooldown; no actual SMTP delivery or scheduling. Custom and campus estimates are opt-in. Batch forecast job saves exploratory outputs to SQLite.
Resource entries are curated subject-level reference links with topic labels, not independently verified deep links for each topic.

## Verification
Run from inner folder: python tests.py (disposable DB; custom artifact written during test). This exercises login/verification, visibility, CRUD, tasks, model calls, exports, imports, cooldown, retraining and preserved record. node --check static/app.js validates JavaScript syntax. browser_test.cjs plus browser_bridge.py provide an optional Playwright exercise using real Flask test-client responses routed into Chromium. Install Playwright separately and run `npx playwright install chromium` before `node browser_test.cjs`; use PYTHON to point to the correct virtualenv. Actual live HTTP server and Chromium launch were blocked inside the development sandbox, so desktop/mobile visual checks remain unverified. Windows and Linux startup instructions were not executed here.

## Scope still outstanding
Production hardening, SQLAlchemy/PostgreSQL migration, full OpenAPI request schemas, live SMTP, timed intervention scheduler, campus-labelled training, all UCI demographic features, a general Kaggle schema mapper, browser-based visual regression, detailed trend/streak/mentor cluster interaction, resource bookmarks, automatic model promotion and a full advanced motion library. This is a working local prototype with verified core APIs, not a production release.

Dataset: Paulo Cortez, Student Performance (2008), UCI Machine Learning Repository. https://doi.org/10.24432/C5TG7T CC BY 4.0 https://creativecommons.org/licenses/by/4.0/. Original CSVs unchanged; derived models and metrics generated locally.
