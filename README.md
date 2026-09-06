# VeriBorder AI

VeriBorder is an AI-assisted border-document screening console for officers, supervisors, and administrators. It turns a document image, with an optional reference face image, into a transparent evidence record and a deterministic risk recommendation. It is decision support, not a replacement for an officer's judgment.

## Features

- Role-based staff authentication with Officer, Supervisor, and Admin permissions.
- Document upload and in-browser camera capture for passport-style images.
- OCR and machine-readable zone (MRZ) extraction.
- MRZ checksum, date, expiry, and nationality-format validation.
- Tamper analysis using error-level analysis and suspicious-region indicators.
- Image metadata inspection for editing-software signatures and related signals.
- Optional face similarity comparison when a reference face is supplied.
- Explainable 0-100 risk scoring with LOW, MEDIUM, HIGH, and CRITICAL levels.
- Hard-fail risk overrides so serious signals cannot be averaged away.
- Evidence views showing extracted fields, validation checks, timings, tamper regions, metadata, face similarity, and score reasoning.
- Supervisor queue for flagged cases with review notes and decisions.
- Paginated audit history and screening search/filtering.
- Admin staff provisioning, server-generated badge IDs, and account deactivation.
- Deterministic synthetic demo cases for genuine documents, altered documents, face mismatches, and no-face workflows.
- Optional Groq-generated officer briefing based only on structured screening output. It never changes the risk score.

## Application areas

| Route | Purpose | Access |
| --- | --- | --- |
| `/` | Product overview and screening entry point | Public |
| `/login` | Staff sign-in | Public |
| `/console` | Create screenings and inspect evidence | Authenticated |
| `/supervisor` | Review flagged screenings | Supervisor, Admin |
| `/audit` | Search screening history and reopen evidence | Authenticated |
| `/admin` | Manage staff and administrative audit events | Admin |
| `/how-it-works` | Screening pipeline and score explanation | Public |
| `/roadmap` | Product delivery roadmap | Public |

The frontend is a React/Vite SPA and the API is FastAPI. In the production image, FastAPI serves the compiled frontend and API from the same origin.

## Screening pipeline

```text
Document + optional face image
          |
          v
Upload validation -> OCR/MRZ -> document validation
          |                         |
          +--> tamper + metadata ----+
          |
          +--> optional face similarity
          |
          v
Explainable weighted risk score and evidence record
```

The deterministic risk engine weights tampering at 35%, validation at 20%, face similarity at 20%, OCR confidence at 15%, and metadata at 10%. When no face is provided, its weight is redistributed across the remaining signals. MRZ failures, low face similarity, tamper indicators, and editing metadata can apply risk-level floors.

## Architecture

```text
React + Vite SPA
        |
        v
FastAPI API
  |-- Supabase Auth for staff identity
  |-- Supabase PostgreSQL for operational data
  |-- Tesseract + Pillow + NumPy for image processing
  |-- deterministic risk engine
  `-- optional Groq API for plain-language briefings
```

## Quick start with Docker

1. Copy the required values into a root `.env` file:

```env
DATABASE_URL=postgresql://...
SECRET_KEY=replace-with-a-long-random-secret
SUPABASE_URL=https://ah.supabase.co
SUPABASE_PUBLISHABLE_KEY=...
SUPABASE_SERVICE_ROLE_KEY=...
```

2. Apply [SUPABASE_SCHEMA.sql](SUPABASE_SCHEMA.sql) to the target Supabase project.
3. Build and start the service:

```powershell
docker compose up --build
```

4. Open `http://localhost:8000`. The API health check is available at `http://localhost:8000/api/health`.

The compose setup stores uploaded evidence in a named Docker volume. Stop it with `docker compose down`; add `-v` only when you intentionally want to remove that volume.

## Local development

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

### Backend

The backend requires Python 3.11+, Tesseract OCR, and the packages in `backend/requirements.txt`. On Windows, install Tesseract separately and add it to `PATH`, then run:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

For direct local backend runs, unset `DATABASE_URL` to use the development SQLite default, or provide a PostgreSQL connection string. The frontend reads an optional separately hosted API URL from `VITE_VERIBORDER_API_BASE` or `frontend/public/config.js`.

## Deployment

The included [render.yaml](render.yaml) deploys the Docker service to Render and uses `/api/health` as its health check. Configure the Supabase and secret environment variables in Render. `GROQ_API_KEY` is optional; leaving it empty disables the briefing action without affecting screening.

Render's free plan has ephemeral storage, so uploaded evidence does not survive a restart or redeploy. Use a persistent disk or external object storage for anything beyond a demonstration.

For cross-origin hosting, set `FRONTEND_ORIGINS` to the frontend origin and use `COOKIE_SAMESITE=none` with `COOKIE_SECURE=true` over HTTPS.

## Demo assets

Synthetic sample documents and faces live in `frontend/public/assets/samples/`. Backend copies under `backend/app/demo_assets/` support deterministic demo records inside Docker. These assets are synthetic and are intended to exercise the pipeline, not to reproduce real passport security features.

## Security and reliability notes

- Backend authorization protects screenings, evidence, reviews, and staff management.
- Uploads are checked by decoded image content, dimensions, MIME type, and size; filenames are generated server-side.
- Staff badge IDs are generated by the server and Supabase/local account provisioning is kept consistent.
- Deactivation preserves historical screenings instead of deleting officer records.
- The optional AI briefing receives structured screening data only; deterministic scoring remains authoritative.
