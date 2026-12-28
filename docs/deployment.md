# Deployment

## Selected production architecture

| Layer | Service | Notes |
| --- | --- | --- |
| PostgreSQL | **Supabase** | Session pooler for the API and migrations. See `docs/database.md`. |
| FastAPI backend | **Render Web Service** | Python service behind Render's HTTPS proxy. |
| Frontend | **Vercel** | Static Vite build served from Vercel's CDN, with the free `*.vercel.app` domain. |
| Institution/news images | Render persistent disk | The media library writes to `backend/uploads/media`. Mount a disk at that path. |
| Private educational documents | **Supabase Storage** | Private bucket; the API streams files through authenticated downloads. |
| Transactional email | **Brevo SMTP** | Verified sender address/domain; production OTP endpoints fail closed without valid SMTP credentials. |
| DNS / TLS | Render + Vercel | HTTPS is terminated by the platforms. |

The frontend and backend are separate origins, for example
`https://hbi.vercel.app` and `https://hbi-api.onrender.com`.

## 1. Database (Supabase)

Follow `docs/database.md` to create the Supabase project, set `DATABASE_URL`
and `ALEMBIC_DATABASE_URL`, run `alembic upgrade head`, and seed the baseline.
Do this before deploying the API.

The Supabase project must not be paused before the first deploy.

### Private documents (Supabase Storage)

Educational materials are stored in a **private** Supabase Storage bucket,
not on Render's disk and not in PostgreSQL.

1. In the Supabase dashboard open **Storage → New bucket**.
2. Name it `educational-documents` (or set `SUPABASE_STORAGE_BUCKET` to the
   name you choose).
3. Leave **Public bucket OFF**. A public bucket would bypass the application's
   role and visibility checks.
4. Copy the project URL and the **service_role** key from
   **Project Settings → API**.
5. Set these Render environment variables:

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_STORAGE_BUCKET=educational-documents
```

`SUPABASE_SERVICE_ROLE_KEY` is backend-only. Never add it to Vercel, a
`VITE_*` variable, the frontend bundle, or Git. The backend never returns a
public object URL: every file is streamed through
`GET /api/materials/{id}/download`, which re-checks the authenticated user's
role and the material's class/public visibility.

Upload permissions:

| Role | Private document permissions |
| --- | --- |
| `SUPER_ADMIN`, `ADMIN` | Full management: list, upload and delete any material (`/api/admin/materials`) |
| `TEACHER` | Upload and manage their own educational documents only (`/api/teacher/materials`) |
| `STUDENT`, `PARENT`, `USER` | No upload routes; can download only published content they are allowed to see |

If `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` are empty, local development
and tests fall back to `backend/uploads/materials`. A production process
refuses to start without Supabase Storage, so documents can never silently be
written to Render's ephemeral container disk.

Existing files in `backend/uploads/materials` are not moved automatically.
Before switching production to Supabase Storage, copy each file into the
bucket under its stored `filename` value (for example
`educational-documents/<uuid>.pdf`), or re-upload the material. The database
row's `filename` column is the object key.

## 2. Backend (Render)

Create a **Web Service** from the GitHub repository:

- Root directory: `backend`
- Runtime: Python 3
- Build command: `pip install -r requirements.txt`
- Start command: `bash start.sh`
- Health check path: `/health`
- Persistent disk (media only): mount at the absolute path that corresponds to
  `backend/uploads`. With a `backend` root directory this is typically
  `/opt/render/project/src/backend/uploads`. Private educational documents use
  Supabase Storage and do not need the disk.

`backend/start.sh` runs `alembic upgrade head` and the idempotent
`python -m app.db.seed` before starting Uvicorn, so the first deploy creates
the schema and baseline rows automatically. Both steps are safe on every
restart: migrations only apply unapplied revisions, and the seed only creates
missing baseline rows, backfills canonical academic fields, and never
overwrites the admin password.

Render's **free** instance type does not support persistent disks. On the free
plan institution/news images are lost on every restart or redeploy; private
educational documents survive because they are in Supabase Storage. For a real
launch attach a disk on a paid instance for media. Also expect the free API to
spin down after inactivity; the first request after that takes a few seconds
to wake it.

Set these environment variables in the Render dashboard (never in Git):

```dotenv
ENVIRONMENT=production
PYTHON_VERSION=3.13.2
DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@<pooler-host>:5432/postgres?sslmode=require
ALEMBIC_DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@<pooler-host>:5432/postgres?sslmode=require
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_STORAGE_BUCKET=educational-documents
SECRET_KEY=<long random value>
REFRESH_SECRET_KEY=<different long random value>
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=14
BACKEND_CORS_ORIGINS=["https://<vercel-domain>"]
BACKEND_TRUSTED_HOSTS=["<render-host>"]
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS=30
RATE_LIMIT_WINDOW=300
FRONTEND_URL=https://<vercel-domain>
BACKEND_URL=https://<render-host>
MAX_UPLOAD_MB=20
ADMIN_EMAIL=<initial admin email>
ADMIN_PASSWORD=<strong initial password>
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_USERNAME=<brevo-smtp-login>@smtp-brevo.com
SMTP_PASSWORD=<brevo-smtp-key>
SMTP_FROM_EMAIL=<verified sender address>
SMTP_FROM_NAME=ثانوية الحسين بولانوار التأهلية
EMAIL_DEV_INCLUDE_CODE=false
```

Notes:

- `BACKEND_CORS_ORIGINS` and `BACKEND_TRUSTED_HOSTS` are parsed as JSON arrays
  by pydantic-settings. Use no trailing slash on origins. Trusted hosts are
  bare hostnames (for example `hbi-api.onrender.com`), never a URL with
  `https://`.
- `ENVIRONMENT=production` enables Secure auth cookies, CSP,
  Permissions-Policy and HSTS, and disables `/docs`, `/redoc` and
  `/openapi.json`. It also makes the app refuse to start if
  `SECRET_KEY` / `REFRESH_SECRET_KEY` are shorter than 32 characters, equal,
  or still the example values. Generate each one separately with:
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- The main admin is created once by the seed from `ADMIN_EMAIL` /
  `ADMIN_PASSWORD`. There are no demo accounts. The database currently
  contains the bootstrap account `admin@example.com`; before launch, sign in,
  change its password at `/profile`, then change the email in Supabase
  (Table Editor → `users`, lowercase) or recreate the still-empty schema and
  rerun the seed with the real `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
- Transactional email uses Brevo's SMTP relay. Verify the sender address/domain
  in Brevo, create SMTP credentials (SMTP & API → SMTP), and set `SMTP_HOST`,
  `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and
  `SMTP_FROM_NAME`.
- If SMTP login fails with `525 5.7.1 Unauthorized IP address`, the Brevo
  account has an SMTP IP allowlist. Open **SMTP & API → SMTP → Authorized
  IPs** and remove the entries (or disable the restriction). Render's free
  instances use dynamic outbound IPs, so an allowlist cannot be maintained.
- Do not run your own TLS terminator in front of Render. Render terminates TLS.

`start.sh` already runs the migrations and seed on every boot. To do it
manually instead (for example before the first deploy, from a machine with the
production `DATABASE_URL` / `ALEMBIC_DATABASE_URL` in `backend/.env`):

```bash
cd backend
alembic upgrade head
python -m app.db.seed
```

Then check:

```bash
curl -fsS https://<render-host>/health
```

Expected: `{"status":"ok"}` over HTTPS.

### OAuth redirect URIs

Register the exact production callback in each provider console:

```text
https://<render-host>/api/auth/oauth/google/callback
```

Set `OAUTH_GOOGLE_CLIENT_ID` / `OAUTH_GOOGLE_CLIENT_SECRET` (and the equivalent
Facebook/Apple variables) only in the backend environment. Never put provider
secrets in the frontend build.

## 3. Frontend (Vercel)

Import the same GitHub repository into Vercel:

- Root directory: `frontend`
- Framework preset: **Vite**
- Install command: `npm ci`
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable (build-time):
  `VITE_API_URL=https://<render-host>/api`

`VITE_API_URL` is compiled into the bundle. Changing it requires a new build;
it is not read at runtime. Do not deploy a build that still contains
`http://localhost:8000/api`.

`frontend/vercel.json` contains the SPA rewrite:

```json
{
  "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }]
}
```

This makes deep links such as `/admin` and `/auth/callback` return the app.
`frontend/public/_redirects` is kept for Netlify/Cloudflare compatibility.

After the first deploy, use the free `https://<project>.vercel.app` domain.
Then update the Render variables that reference the frontend:

- `FRONTEND_URL=https://<project>.vercel.app`
- `BACKEND_CORS_ORIGINS=["https://<project>.vercel.app"]`

Also replace the relative URLs in `frontend/public/sitemap.xml` and the
`Sitemap:` line in `frontend/public/robots.txt` with the final absolute
domain, then redeploy the frontend. Search engines require absolute sitemap
URLs.

Redeploy/restart the Render service after changing them.

If you later attach a custom domain, update those two values and the OAuth
redirect URI again.

## 4. Uploads and backups

The two upload paths have different backends:

- **Institution/news images** — the media library writes to
  `backend/uploads/media` and serves published images from `/uploads/media`.
  In production mount a Render persistent disk at `backend/uploads` or the
  images are lost on restart.
- **Private educational documents** — teacher/admin uploads go to the private
  `SUPABASE_STORAGE_BUCKET` in Supabase Storage. They are never publicly
  mounted; authorised users download them through
  `/api/materials/{id}/download`.

Back up PostgreSQL, the media directory, and the private Storage bucket.
Supabase Free does not include scheduled database backups; export a `pg_dump`
regularly and keep it outside Supabase (see `docs/database.md`). Storage
objects are not included in a database dump — copy the bucket to another
location if you need an independent backup.

## 5. Production checklist

1. Supabase project created; pooled/direct URLs stored only in Render's secret
   store.
2. `alembic upgrade head` succeeded; 50 application tables present; seed run
   once.
3. Backend `/health` returns 200 over HTTPS.
4. `BACKEND_CORS_ORIGINS` contains exactly the public frontend origin.
5. `BACKEND_TRUSTED_HOSTS` contains exactly the public API host.
6. `/docs`, `/redoc`, `/openapi.json` return 404 in production.
7. Login, refresh, logout, OTP/password-reset email, and one role-protected
   endpoint tested against the public URL.
8. Frontend built with the production `VITE_API_URL`; SPA deep links (for
   example `/admin`) return `index.html`.
9. Brevo SMTP credentials and sender address/domain verified;
   `EMAIL_DEV_INCLUDE_CODE=false`.
10. Supabase Storage bucket created and **private**; `SUPABASE_URL`,
    `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_STORAGE_BUCKET` set in Render.
11. Media persistent disk mounted and included in backups; private Storage
    bucket included in the backup plan.
12. `SECRET_KEY` and `REFRESH_SECRET_KEY` are strong, different, and not the
    example values.
13. Database, media and Storage backups tested by restoring to a scratch
    location.
14. Admin password changed after the first login; bootstrap
    `admin@example.com` replaced with the school's real address.
15. No demo accounts, demo content, or localhost URLs remain in production.

## Verification commands

```bash
cd backend && pytest
cd frontend && npm run typecheck && npm run lint && npm run test && npm run build
```

All four frontend commands and the backend suite must pass before publishing.

## Remaining blockers

- Render and Vercel projects must be created and connected to the GitHub
  repository.
- The production Render hostname and Vercel domain must be known before the
  final `VITE_API_URL`, CORS, trusted-host, and OAuth values can be set.
- Brevo SMTP credentials and a verified sender/domain are required for real
  OTP, password-reset, and invitation emails.
- Deployment is **not** complete until the public frontend, API, database, and
  email flows have been tested end to end.
