# MedGuardian AI

Patient-facing research prototype that estimates drug–drug interaction (DDI) risk **conditioned on the individual
patient**. Patients upload a blood/lab report, review and correct what was extracted, keep a medication list, and
run a trained XGBoost model on their longitudinal record.

> [!WARNING]
> Research prototype trained on synthetic (Synthea) patients. It is **not** a medical device, is not clinically
> validated, and must not be used to make decisions about medicines.

## Features

* **Report extraction:** text PDFs, scans and photos. Scans are read with local Tesseract OCR, then checked by Gemini.
  The patient reviews and corrects every value before it is saved.
* **Longitudinal record:** lab trends, conditions, allergies and medication history. Corrections never overwrite data.
* **Pairwise risk:** a calibrated probability, risk tier and alert for every pair of active, model-matched medicines.
* **Explanations:** per-pair SHAP contributions, changes since the previous assessment, and a printable summary.
* **What-if simulator:** try a different regimen or lab values without saving anything.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.14, FastAPI, SQLAlchemy 2, Alembic, uv |
| Database | PostgreSQL |
| Model | XGBoost, scikit-learn isotonic calibration, SHAP |
| Extraction | pypdf, Tesseract OCR, Google Gemini |

## Project structure

```
├── backend/    FastAPI app (app/), database migrations and tests
├── frontend/   Next.js web app
└── modal/      trained model artifacts and the training pipeline (01–06)
```

## Model performance

Test-set metrics recorded in `modal/model_metadata.json`, at an alert threshold of 0.4804:

| AUROC | AUPRC | F1 | Precision | Recall | Brier score |
|---|---|---|---|---|---|
| 0.969 | 0.851 | 0.762 | 0.821 | 0.711 | 0.033 |

These come from synthetic patients and do **not** indicate clinical accuracy. See [Known limitations](#known-limitations).

## How the pieces fit

```
Browser ──► Next.js :3000 ──/api/* proxy──► FastAPI :8000 ──► PostgreSQL (medguardian_ai)
                                             │
                                             ├─ text PDF: pypdf text ─► redaction ─► Gemini (structured JSON)
                                             ├─ scan/photo: local Tesseract OCR ─► redact text + black out ID lines
                                             │      in page image ─► Gemini checks OCR text against the image
                                             │      (structured JSON + list of OCR corrections)
                                             └─ inference adapter ─► modal/ artifacts (XGBoost, isotonic, SHAP)
```

The browser only talks to the Next.js origin, so the HTTP-only session cookie is first-party and the backend URL
and Gemini key never reach client code.

## The model's input contract

Derived from `modal/01_clean_synthea.py`, `05_merge_features.py` and `06_train_model.py`,
and verified by tests that rebuild **all 3,180 training rows exactly** from semantic patient data.

| Input | Encoding (unchanged from training) |
|---|---|
| Sex | `GENDER`: M → 1, F → 0 (required) |
| Age | `2026 − birth year` (training hard-codes 2026) |
| 6 labs | ALT, AST (U/L), creatinine in blood and in serum/plasma (mg/dL), eGFR **MDRD** (mL/min/1.73m²), urine microalbumin/creatinine (mg/g). Latest value. Missing → training median + `_missing = 1` |
| 13 conditions, 19 allergies | Binary: any record → 1, else 0 |
| Drug pair | `drugA_freq`, `drugB_freq`: frequency encoding over the 124 training drug names |

* **Prediction unit:** one drug *pair*. Every pair of active, model-matched medications is scored. Drug A is the
  earlier-started entry, mirroring the order-of-appearance pairing in `05_merge_features.py`.
* **Outputs:** calibrated probability (`calibrated_classifier.joblib`), uncalibrated base-model probability
  (`xgb_model.json`), risk score = probability × 10, tier (≥7 high/"severe", ≥4 moderate, ≥2 mild, else low/"none"), and alert = probability ≥ 0.4804 (`model_metadata.json`).
* **SHAP:** `shap_explainer.joblib` explains the *base* XGBoost model in log-odds (verified additive to <1e-5). The
  displayed probability comes from the separately fitted 3-fold calibrated ensemble, and the UI says so.
* **Doses are not model inputs.** They are recorded for history only.

### Optional architecture components

| Component | Status in this app |
|---|---|
| XGBoost + isotonic calibration | ✅ used as-is |
| SHAP TreeExplainer | ✅ per-pair top contributions |
| What-if simulator | ✅ re-runs the same model on a hypothetical regimen or labs; never persisted |
| Quadratic dose surface | ⚠️ shown as **illustrative only**: `06_train_model.py` fits it to a hand-written synthetic formula, not data, and it is not pair-specific |
| Neo4j CYP450 knowledge graph | ❌ not implemented; the model has no KG features |
| Drift monitoring, continual learning | ❌ not implemented. The deployed model is never retrained |

## Historical data policy

* Every report, lab value, medication entry and prediction is kept. Corrections create new rows that point at the
  rows they replace (`supersedes_id`, `extracted_snapshot`). Nothing is overwritten.
* Each lab feature uses the **latest verified** measurement by date (the only temporal behaviour in the contract).
  Old values are used as-is (the model has no staleness rule) but are flagged in the UI when over a year old.
* Only currently active medications are paired. Past medications are never assumed active.
* Each prediction stores an immutable `input_snapshot`: patient inputs, every lab value with its date/source/report,
  the medication regimen, the exact 48-value feature vector per pair, model version (hash of the artifacts) and
  preprocessing version. A regimen snapshot is linked via `medication_regimens`.
* Predictions are blocked until the patient has confirmed the condition/allergy checklist (the model treats "not
  listed" as absent) and has at least two medications matched to the model's drug list.

## Getting started

### Prerequisites

PostgreSQL, [`uv`](https://docs.astral.sh/uv/) (Python 3.14), Node.js with npm, `tesseract` with English language
data, `poppler` (for `pdftoppm`), and a Google Gemini API key.

On Arch-based Linux the OCR data is `sudo pacman -S tesseract-data-eng`. Without it, text-based PDFs still work.
Scanned files fail with a clear "OCR unavailable" message, and the patient can still enter values by hand.

```bash
git clone https://github.com/Chirag-Jamariya/medguardian-ai.git
cd medguardian-ai
```

### 1. Database

Run as a PostgreSQL superuser:

```bash
psql -d postgres <<'SQL'
CREATE ROLE medguardian LOGIN PASSWORD 'choose-a-password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE medguardian_ai OWNER medguardian;
CREATE DATABASE medguardian_ai_test OWNER medguardian;   -- used only by tests
REVOKE ALL ON DATABASE medguardian_ai FROM PUBLIC;
REVOKE ALL ON DATABASE medguardian_ai_test FROM PUBLIC;
SQL
```

### 2. Backend

```bash
cd backend
cp .env.example .env        # then set the database password, SESSION_SECRET and GEMINI_API_KEY
uv sync                     # creates .venv from uv.lock
uv run alembic upgrade head # migrations
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

API docs: http://127.0.0.1:8000/docs (the OpenAPI JSON is at `/openapi.json`). `GET /health` checks the DB and
the model.

Gemini: `GEMINI_MODEL` defaults to `gemini-3.1-flash-lite`. Calls are retried up to 3 times on 429/5xx overload
errors. An optional `GEMINI_FALLBACK_MODEL` (empty by default) is tried after that. If Gemini stays busy, the
report is marked "busy, try again" and can be retried from its page. Older names such as `gemini-2.5-flash` return
404 for new keys.

OCR verification: for scans and photos, OCR runs locally with Tesseract first. Lines containing identifiers
(name, phone, email, ID, DOB labels) are redacted from the text and blacked out across the full width of the page
image. The OCR text and the redacted page images (JPEG, max 2000 px) then go to Gemini. Gemini reads the values
from the image and lists every OCR mistake it corrected. The review screen shows those corrections, and any value
that differs from the OCR text. Set `GEMINI_VERIFY_OCR_WITH_IMAGES=false` to send text only.

Pinned for artifact compatibility: `scikit-learn==1.9.0` and `xgboost-cpu==3.2.0` (the versions that pickled the
artifacts; the CPU build avoids a 300 MB CUDA dependency). `numba` is required only because the pickled SHAP
explainer references it.

### 3. Frontend

```bash
cd frontend
npm install
npm run build && npm run start      # or: npm run dev
```

Open http://localhost:3000. `BACKEND_URL` (default `http://127.0.0.1:8000`) controls the proxy target.

## Tests and checks

```bash
cd backend
uv run pytest                 # model contract, units, OCR/validation, API, E2E workflow, authz
uv run ruff check app tests
uv run mypy app
uv run alembic check          # models and migrations in sync

cd ../frontend
npm test                      # vitest
npm run typecheck && npm run lint && npm run build
```

Tests use only `medguardian_ai_test`. The suite refuses to start unless `TEST_DATABASE_URL`'s database name ends in
`_test`, and truncates only that database. Gemini is replaced by a fake extractor. Model tests compare against
direct calls to the original artifacts; no expected scores are hard-coded.

## Security notes

* Argon2 password hashing. Server-side sessions (only a SHA-256 of the token is stored). HTTP-only `SameSite=Lax`
  cookie, `Secure` when `COOKIE_SECURE=true`. Session-bound CSRF token in the `X-CSRF-Token` header plus an
  Origin check on every state-changing request. Simple failed-login throttle. Account deactivation revokes all
  sessions.
* Every query is scoped to the authenticated patient. Other patients' IDs return 404, including IDs smuggled into
  request bodies.
* Uploads: 10 MB, extension + magic bytes + integrity (pypdf / Pillow verify, decompression-bomb limit), stored
  outside any web root with random names and mode 600.
* Text sent to Gemini has names, contact details, IDs and DOB lines redacted. For scans, the page image is also
  sent, with those lines blacked out. Image redaction depends on Tesseract recognising the line, so an identifier
  it misreads (e.g. handwriting, an unlabelled name) can still be visible in the image. The document is wrapped as untrusted
  data, and the response must pass a strict Pydantic schema. Values not literally found in the source text are
  highlighted for the patient.
* Audit log records events, counts and error codes, not lab values or drug names.

## Known limitations

* **Gemini availability**: in a live check, on a deliberately degraded scan, Tesseract misread AST
  `35` as `3`, `U/L` as `UL` and `0.7 - 1.3` as `07-13`. `gemini-3.1-flash-lite` caught and corrected all three
  from the image. Google often returns 503 "high demand", which the retries absorb but which slows extraction
  (~25–65 s). Gemini rejected JSON-Schema numeric/array bounds with 400, so those are enforced server-side instead.
* **Model behaviour**: trained on 102 synthetic patients with TWOSIDES labels. It
  responds mainly to drug-frequency and demographic features, not pharmacology, so scores can look clinically
  implausible. Example from a smoke test: ibuprofen + acetaminophen scored higher than warfarin + ibuprofen.
* Drug matching is limited to the 124 Synthea-derived names. There is no RxNorm service, so
  unmatched drugs are kept but not scored.
* The model expects MDRD eGFR. CKD-EPI values are not mapped automatically, and the patient must choose.
* Age uses the training script's fixed reference year (2026).
* Background processing uses FastAPI `BackgroundTasks` (in-process). A production deployment would use a job queue.
