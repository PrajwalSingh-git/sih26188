# VeriBorder AI — full stack

AI-assisted document screening and risk assessment. FastAPI + PostgreSQL backend
doing real server-side OCR/MRZ validation, tampering analysis, and face
similarity; a static frontend; JWT auth with admin/officer roles; an optional
AI officer-briefing feature via Groq.

This is genuinely runnable code, not a mockup — but it wasn't built or tested
by actually running it end-to-end, because the environment that built it has
no network access and can't run Docker or a database. The Python service
logic (OCR, MRZ checksums, tampering, validation, risk engine) *was*
functionally tested against a real Tesseract binary and real generated
images. The FastAPI wiring, auth, and database layer were checked for syntax
correctness only. Test it yourself before relying on it — see "First run
checklist" below.

## Architecture

```
frontend/          static HTML/CSS/JS (no build step)
  index.html          marketing/landing page
  how-it-works.html   pipeline explainer
  roadmap.html         product roadmap
  login.html           officer sign-in
  console.html          screening tool (requires login)
  admin.html            employee account management (admin only)
  config.js            API base URL (same-origin by default)

backend/
  app/main.py           FastAPI app, mounts API + static frontend
  app/models.py         SQLAlchemy: Officer, Screening
  app/auth.py            JWT via httpOnly cookie, password hashing
  app/routers/          auth, admin, screenings endpoints
  app/services/         ocr, tampering, face, validation, risk_engine, briefing

docker-compose.yml   Postgres + the app, one command
render.yaml           Render Blueprint for cloud deployment
.github/workflows/    optional GitHub Pages deploy for the frontend
```

The backend serves the frontend itself (`StaticFiles` mount in `main.py`), so
same-origin deployment (Docker, or a single Render service) needs no CORS
configuration and no separate hosting step at all.

## Quick start (local, Docker)

```bash
cp .env.example .env        # edit SECRET_KEY; GROQ_API_KEY is optional
docker compose up --build
```

Open http://localhost:8000. Two accounts are seeded automatically on first
startup:

| Role    | Badge ID   | Password      |
|---------|-----------|---------------|
| Admin   | ADMIN-001 | admin12345    |
| Officer | OFF-102   | changeme123   |

**Change or remove these before any real deployment** — they're in
`backend/app/seed.py`.

Sign in as the admin to create real employee accounts at `/admin.html`.
There is no public self-registration endpoint — accounts are admin-only by
design.

## Running without Docker

Two things Docker was doing for you that you now need yourself: a
Tesseract OCR binary on `PATH`, and a database. Everything else is a normal
Python virtualenv.

**1. Install Tesseract** (the OCR *binary* — `pytesseract` is just a wrapper
around it, this is not optional):

```bash
# macOS
brew install tesseract
# Ubuntu/Debian
sudo apt-get install tesseract-ocr
# Windows
# https://github.com/UB-Mannheim/tesseract/wiki — installer adds it to PATH
```

Verify with `tesseract --version`.

**2. Set up the Python environment:**

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**3. Database — pick one:**

- **SQLite (default, zero setup):** do nothing. `config.py` defaults
  `DATABASE_URL` to `sqlite:///./veriborder.db` — a file created next to
  wherever you run uvicorn from. Fine for local dev and demos; not what
  Docker/Render use (they use Postgres), so behavior should match but isn't
  byte-for-byte identical to production.
- **Postgres (matches Docker/Render exactly):** install Postgres locally,
  create a database, then set `DATABASE_URL` before running, e.g.:
  ```bash
  export DATABASE_URL="postgresql://youruser:yourpass@localhost:5432/veriborder"
  ```

**4. Run it:**

```bash
# still inside backend/, with the venv active
export SECRET_KEY="something-random-for-local-dev"
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 — `main.py` resolves the `frontend/` folder
relative to its own location, so it finds `../../frontend` automatically
whether you're running this way or via Docker. No path editing needed.

**One thing to know:** the default `UPLOAD_DIR` is `./data/uploads`
(relative to wherever you launched uvicorn from), and `DATABASE_URL`
defaults to a `veriborder.db` SQLite file in the same place — so run
consistently from the `backend/` directory, or set both env vars explicitly
if you run from somewhere else.

To reset from scratch: stop the server, delete `veriborder.db` and the
`data/` folder, restart — the two seed accounts get recreated automatically.

### Convenience script

`backend/run_local.sh` wraps steps 2–4 above (creates the venv if missing,
installs deps, runs uvicorn). Run it from the `backend/` directory:

```bash
cd backend && ./run_local.sh
```

## First run checklist

Since this wasn't run end-to-end before delivery, verify these once, in order:

1. `docker compose up --build` completes without errors and `docker compose ps`
   shows both `db` and `app` healthy.
2. http://localhost:8000/api/health returns `{"status":"ok"}`.
3. Log in as `OFF-102`, load the "Sample: genuine" document + "Sample:
   matching face", click **Run screening** — confirm you get a LOW-risk
   result with all MRZ checksums passing.
4. Reload the page and confirm the audit trail still shows that screening —
   this is the real point of the backend (persistence across reloads/restarts,
   which the earlier client-only version couldn't do).
5. Log in as `ADMIN-001`, create a new officer at `/admin.html`, then sign in
   as that new officer to confirm it works end-to-end.

If step 1 fails, check `docker compose logs app` — the most likely culprit is
a Postgres connection race (the `depends_on: condition: service_healthy` in
`docker-compose.yml` should prevent this, but if it doesn't on your machine,
restart with `docker compose up` again).

## Optional: AI officer briefing (Groq)

The risk score is always computed by the deterministic engine in
`services/risk_engine.py` — nothing about detection or scoring depends on an
LLM. The optional briefing feature only *narrates* an already-computed
result in plain language, and is off by default.

To enable it: get a free key at https://console.groq.com, set
`GROQ_API_KEY` in `.env`, restart. A "✨ Generate AI briefing" button will
appear on screening results. `GET /api/config` is how the frontend checks
whether it's enabled — worth curling directly if the button doesn't appear.

## Deployment

### Option A — single service (simplest)

Deploy the whole thing (frontend + API + DB) as one Render Blueprint:

1. Push this repo to GitHub.
2. In Render: New → Blueprint → point at your repo → it reads `render.yaml`.
3. Set the `GROQ_API_KEY` secret in the Render dashboard if you want the
   briefing feature (marked `sync: false` in the blueprint, so Render will
   prompt for it).
4. Done — same-origin, no CORS, no cookie complications. This is the
   configuration `render.yaml` assumes by default.

Note the free-tier caveat in `render.yaml`: Render's free web services don't
support persistent disks, so uploaded document images won't survive a
redeploy. Fine for a demo, not for production — upgrade the instance type and
uncomment the `disk:` block for anything real.

### Option B — split hosting (frontend on GitHub Pages, backend on Render)

This is what you'd do to get a free `https://you.github.io/...` URL for the
marketing pages while the API runs on Render.

1. Deploy the backend via Render Blueprint as in Option A, but change two
   env vars in the Render dashboard:
   - `COOKIE_SAMESITE` → `none` (cross-site cookies require this)
   - `FRONTEND_ORIGINS` → `https://<your-username>.github.io` (no trailing slash)
2. In your GitHub repo: Settings → Pages → Source → **GitHub Actions**.
3. Settings → Secrets and variables → Actions → Variables → add
   `API_BASE_URL` = your Render backend's URL (e.g.
   `https://veriborder-api.onrender.com`, no trailing slash).
4. Push to `main` — `.github/workflows/gh-pages.yml` deploys `frontend/` to
   Pages, substituting `API_BASE_URL` into `config.js` at build time.

Cross-site cookies only work over HTTPS with `SameSite=None; Secure` — both
GitHub Pages and Render provide HTTPS by default, so this works, but it
*will not* work if you try to point a GitHub Pages frontend at a plain-http
backend.

## Environment variables

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql://veriborder:veriborder@db:5432/veriborder` | Set by Docker Compose / Render automatically |
| `SECRET_KEY` | `change-this-secret-in-production` | JWT signing key — **change this** |
| `UPLOAD_DIR` | `/data/uploads` | Where document/face images are stored on disk |
| `COOKIE_SECURE` | `false` | Set `true` for any HTTPS deployment |
| `COOKIE_SAMESITE` | `lax` | Set `none` for split (cross-origin) hosting — requires `COOKIE_SECURE=true` |
| `FRONTEND_ORIGINS` | `` (empty) | Comma-separated allowed origins for CORS; empty = same-origin only |
| `GROQ_API_KEY` | `` (empty) | Optional — enables the AI briefing feature |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | Any Groq-hosted chat model |

## Known limitations (honest, not hidden)

- **passlib/bcrypt version pinning**: `passlib` 1.7.4 breaks against `bcrypt`
  4.1+ (it reads an internal `__about__` attribute that newer bcrypt removed,
  which manifests as a confusing `password cannot be longer than 72 bytes`
  error at startup regardless of your actual password). `requirements.txt`
  pins `bcrypt==4.0.1` to avoid this — don't `pip install -U bcrypt` without
  checking passlib compatibility first.
- **Schema migrations**: uses `Base.metadata.create_all()` on startup, not
  Alembic. Fine for a fresh deploy; if you change `models.py` later on a
  live database, you'll need to handle the migration yourself (Alembic is a
  reasonable next step, deliberately left out to keep this deliverable
  scoped).
- **Face similarity** is a perceptual-hash + color-distance heuristic, not a
  trained face-embedding model — a similarity signal for a human to
  sanity-check, not a biometric match. Swapping in `face_recognition`/dlib or
  a hosted vision API is a drop-in replacement in `services/face.py`.
- **Tampering detection** (ELA) is a real, working forensic *indicator*, not
  a certified forensic tool — it flags localized compression anomalies for
  human review.
- **OCR accuracy** depends heavily on image quality/font, like any OCR
  system — the synthetic sample documents use a clean rendered font
  specifically so the demo path is reliable; real photographed documents
  will vary.
- **Free-tier hosting caveats**: Render's free Postgres can be paused/evicted
  after inactivity, and free web services don't support persistent disks
  (uploaded images won't survive a redeploy). Fine for demoing, not for
  production traffic.
- **Admin registration is currently open to any authenticated admin** — for
  a real deployment with multiple trusted admins, consider an audit log of
  who created which account (not implemented here).

## UX + performance update

- Added a warm, light visual theme with animated cards, scroll reveals, floating background accents, hover motion, loading shimmer, and reduced-motion support.
- Added password visibility toggles on sign-in and admin account creation.
- Added lazy image decoding/loading where applicable.
- Added browser-side image resizing/compression before upload to reduce Render transfer time.
- Added a browser OCR fallback (`Tesseract.js`) so officers can extract readable text even when server MRZ parsing is inconclusive.
- Reworked server OCR to avoid two full-page Tesseract passes: one full-page pass plus a small MRZ-region pass only when required.
- Added backend timing data to screening responses so upload/OCR/tamper/face latency can be measured instead of guessed.
- Added a lightweight `/api/health` warm-up when the console opens and every four minutes while it is open. This helps reduce Render free-tier cold-start delay while the officer is actively using the console.
- Demo document samples remain synthetic and visibly marked as specimens; they do not reproduce real passport security features. The supplied portrait references are used only as demo portrait assets.

### Render latency note

The free Render instance can sleep when idle. The first request after sleeping can therefore still be slow even after frontend optimization. The biggest production improvement is using a non-sleeping instance. For the demo, opening the console first (which now warms `/api/health`) and keeping the console open removes much of the repeated cold-start penalty.

## Console v3 updates

This build fixes the console composition and review workflow based on the latest UI pass:

- The console is now a true two-column workspace: document/face intake on the left, risk + validation + evidence on the right. This removes the previous broken DOM nesting that caused the audit heading to appear beside the table and created excess page height.
- The console shows only the **latest 10 screenings**. `audit.html` is the separate full-history page.
- `review.html` is a dedicated flagged-document verification workspace for MEDIUM/HIGH/CRITICAL screenings. It exposes the stored document image, extracted identity fields, validation failures, OCR confidence, tamper score, face similarity and risk evidence in one view.
- Review decisions (`verified`, `escalated`, `needs_more_evidence`) are persisted in the new `screening_reviews` table rather than only in browser localStorage.
- Removed the browser OCR fallback button and the Tesseract.js CDN dependency from the console. Server OCR remains the authoritative extraction path.
- MRZ OCR now uses a dedicated lower-page crop, grayscale/threshold variants, a strict MRZ character whitelist and checksum-aware recovery. If the MRZ DOB is damaged but the biodata page contains a readable written date, the UI can display that recovered DOB while the original MRZ checksum failure remains visible in validation/risk evidence.
- Demo specimen identity is now **ANANYA SINGH**, female, with a display DOB of **11 SEP 2005**. The specimen remains clearly marked as synthetic and not a travel document.
- Fixed duplicate modal markup, console overflow behavior, responsive audit tables and mobile result focus after a screening.

## Recommended next optimisations

### Highest priority
1. **Keep Render warm for demos** or use a non-sleeping instance. Cold-start latency is still outside application code and can dominate the first request.
2. **Move uploads to object storage** (S3-compatible storage or Cloudinary) for production. Store only the object key/URL in Postgres; do not depend on Render's local filesystem for uploaded evidence.
3. **Add a background job queue** for expensive OCR/ELA/face work if you need sub-second UI response. The API can return a screening ID immediately and stream/poll stage status.
4. **Add database indexes** for `screenings.created_at`, `screenings.risk_level`, and review status if the history grows beyond demo scale.
5. **Add structured request IDs and timing logs** so Render logs can distinguish cold start, upload, OCR, tamper, face and database latency.

### Detection quality
- Use a dedicated MRZ OCR model/service for production passports rather than relying only on generic Tesseract.
- Keep checksum validation independent from OCR confidence. A visually plausible field should never silently turn a failed MRZ checksum into a pass.
- Add document-type classification before OCR so passport/ID/visa layouts use the correct crop and parser.
- Add a manual correction workflow that records who corrected a field, the original OCR value and the corrected value.
- Treat face similarity as a supporting signal only; calibrate thresholds on a real validation set before using it operationally.

### UX/product
- Add a persistent **review status filter** to the audit page: Unreviewed / Verified / Escalated / Needs more evidence.
- Add a compact **decision summary bar** at the top of the review page so an officer can see the overall outcome before opening every evidence section.
- Add **export to CSV/PDF** for audit records, with redaction controls for sensitive fields.
- Add keyboard navigation and accessible focus states for the upload, review and evidence workflows.
- Add a visible **processing timer** and per-stage duration badges after each screening.
- Add a **compare document vs reference face** evidence view rather than making the officer switch context.

### Security / deployment
- Never commit `.env` or API keys. This v3 package intentionally removes the previous `.env` file and leaves `.env.example` as the safe template.
- Rotate any API key that was previously present in the distributed `.env`; assume it is compromised once it has been shared or committed.
- Replace demo credentials before deployment.
- Use HTTPS, secure cookies, a strong random `SECRET_KEY`, restricted CORS origins and rate limiting in production.
- Add retention/deletion policies for uploaded identity documents and face images.

## v3 validation performed

- Python backend modules compile successfully.
- Frontend inline JavaScript passes `node --check` after extraction.
- All frontend HTML files were checked for duplicate IDs and broken local links.
- MRZ checksum parsing was tested with the synthetic ANANYA SINGH specimen data.

## v4 console fixes

- Live pipeline is now directly below the document/reference-face screening area.
- Console shows the latest 10 persisted records and links to the full Audit page.
- Total-screened and High/Critical stat cards link to filtered audit views.
- Flagged review remains restricted to MEDIUM/HIGH/CRITICAL records.
- Synthetic genuine/altered samples can render a deterministic local demo result without creating a database record; real uploaded files still use the backend screening pipeline.
- Genuine sample DOB is `11 SEP 2005`; issue/expiry dates are kept separate.
- Navigation uses a stable three-column layout so Home/Console controls do not shift the center navigation.
- OCR now ranks MRZ candidates by checksum quality and can recover a DOB from its labelled biodata field when OCR damages the MRZ representation.
