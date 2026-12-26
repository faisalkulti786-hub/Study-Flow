# Verification performed

- Training: all three supervised algorithms (score and classification variants) and K-Means fit on both cached UCI files; train-fold cross-validation; held-out metrics and PCA saved.
- Saved predictions: 627 regression and paired risk-classification outputs (three models × 209 held-out records) recomputed and compared with stored outputs and metrics.
- Flask test-client: register, verify, sign-in, demo role scope, CRUD and validation, campus exploratory estimate, batch, tasks, 40 resources, PDF/CSV responses, CSV import, email previews/cooldown, and a completed background custom retraining job.
- Database: original student and assessment column values and IDs match source DB; Faisal remains a non-demo student.
- JavaScript: node --check passes. OpenAPI route inventory and local Swagger assets return HTTP 200 via Flask test client.
- Live server attempted; socket bind refused by execution environment. Chromium launch failed (SIGABRT, EPERM). Desktop/mobile visual checks and real HTTP browser interaction remain unverified. The browser test harness is included to rerun outside the sandbox.
- Windows/Linux execution not tested. This package is intended for local development/demo, not public deployment.

Important: because UCI is a secondary-school benchmark, campus transfer predictions are explicitly exploratory; no campus-labelled training data was available. Email previews only. See README Scope still outstanding.
