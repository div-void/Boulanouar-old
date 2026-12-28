# ثانوية الحسين بولانوار التأهلية — HBI Platform

Production-oriented full-stack educational platform for ثانوية الحسين بولانوار التأهلية (Al-Hussein Boulanouar Qualifying High School) with an Arabic-first public site, secure role-based portals, FastAPI, PostgreSQL, React, TypeScript, Tailwind CSS, and a performance-aware Three.js hero experience.

## Stack

- Frontend: React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, React Hook Form, Zod, Lucide React, React Three Fiber, Drei
- Backend: FastAPI, Pydantic, SQLAlchemy 2, Alembic, JWT authentication (separate access/refresh secrets), RBAC
- Database: PostgreSQL (Supabase; see `docs/database.md`)
- Storage: Supabase Storage for private educational documents; local media store for institution/news images
- Languages: Arabic (default, RTL), English and French

## Roles

| Backend role | UI role | Scope |
| --- | --- | --- |
| `SUPER_ADMIN` | General Admin | Entire platform: institutions, users, managers, teachers, students, classes, activities, audit, reports |
| `ADMIN` | Institution Director / Manager | Own institution only: students, teachers, classes, activities, announcements, facilities, reports |
| `TEACHER` | Teacher | Assigned classes/students only: assignments, attendance, schedule, resources |
| `STUDENT` | Student | Personal scope: classes, grades, assignments, schedule, activities |
| `PARENT` | Parent | Linked children only |
| `USER` | Regular user | Public account with profile/settings |

Authorization is enforced server-side by `require_roles(...)` dependencies on every protected endpoint; the frontend guards are a convenience only.

## Setup (no local PostgreSQL/Docker needed)

1. Copy environment files:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

2. Set the external PostgreSQL connection in `backend/.env`:

```
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/DB_NAME
# Optional: direct (non-pooled) URL for Alembic; falls back to DATABASE_URL.
ALEMBIC_DATABASE_URL=
SECRET_KEY=<random>
REFRESH_SECRET_KEY=<random>
```

For Supabase, use the session pooler host on port 5432 for both
`DATABASE_URL` and `ALEMBIC_DATABASE_URL` (or a direct connection for Alembic
when the project provides one). The exact format and connection details are
documented in `docs/database.md`.

3. Backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head      # applies schema to the external database
python -m app.db.seed     # roles + site identity + main admin (ADMIN_EMAIL/ADMIN_PASSWORD)
uvicorn app.main:app --reload
```

The seed creates the six roles, the site settings singleton and the five
activity categories. The MAIN ADMIN account is provisioned from
`ADMIN_EMAIL`/`ADMIN_PASSWORD` (bcrypt-hashed; never hardcoded). No demo
accounts are created. Institutional content (events, activities, gallery,
news, announcements) intentionally starts EMPTY — create it through the
admin dashboard.

## Staff onboarding (invitation codes)

The MAIN ADMIN issues single-use invitation codes (`/admin/invitations`)
for MANAGER and TEACHER roles. Codes are cryptographically random
(`secrets.token_urlsafe`), stored as SHA-256 hashes, expire (default 31
days), are revocable, and are consumed atomically at redemption. The role
comes from the invitation row — a code can never grant SUPER_ADMIN.

4. Frontend:

```bash
cd frontend
npm install
npm run dev
```

The frontend talks exclusively to the real backend — there is no mock data
mode. An unreachable backend or empty database shows proper error/empty
states.

## Authentication

- Email + password sign in / sign up (`POST /api/auth/login`, `/register`)
- JWT access + refresh tokens with distinct signing secrets and token types; automatic refresh from the API client; logout everywhere via session expiry handling
- Password reset request endpoint and change-password endpoint
- Social login buttons for Google / Facebook / Apple. Providers stay disabled until configured through environment variables (`OAUTH_GOOGLE_CLIENT_ID`, `OAUTH_GOOGLE_CLIENT_SECRET`, same pattern for `OAUTH_FACEBOOK_*` and `OAUTH_APPLE_*`). The login page queries `/api/auth/oauth/{provider}/status` and only redirects when the backend reports the provider as configured — no fake OAuth flows.
- Google OAuth is fully implemented server-side: `GET /api/auth/oauth/google/start` builds the authorization URL (signed state bound to an HttpOnly cookie, 10-minute TTL) and redirects to Google; `GET /api/auth/oauth/google/callback` exchanges the code server-side (client secret never leaves the backend), validates the identity through Google's userinfo endpoint (email must be verified), links or creates the user by email, and redirects to the frontend `/auth/callback` route with the standard TokenPair in the URL fragment. Facebook/Apple remain placeholders until their exchange is implemented.
- Required Google Cloud Console redirect URI (local development): `http://127.0.0.1:8000/api/auth/oauth/google/callback` — derived from `BACKEND_URL`, must be registered exactly.

## Verification

Backend (runs hermetically — no database or .env required):

```bash
cd backend
pytest
```

Frontend:

```bash
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

## 3D And Fallback

The hero lazy-loads React Three Fiber and detects WebGL support. If WebGL is unavailable, the institution photo and 2D depth cards remain visible. Motion is reduced when `prefers-reduced-motion` is enabled.

## Images / Media

Authorized staff (admin/manager) upload images through the media library
(`/admin/media`). Uploads are validated server-side: extension allow-list,
MIME allow-list, magic-byte signature check and size cap
(`MAX_UPLOAD_MB`), and stored under server-generated UUID filenames —
client filenames are never used. The public gallery shows published
images only.

## Private educational documents

Teacher PDFs, Office files and archives are stored in a **private** Supabase
Storage bucket (`SUPABASE_STORAGE_BUCKET`). They are never mounted as public
static files. Downloads go through `GET /api/materials/{id}/download`, which
re-checks the authenticated user's role and the material's class/public
visibility.

- `SUPER_ADMIN` / `ADMIN`: list, upload and delete any material through
  `/api/admin/materials`.
- `TEACHER`: upload and manage their own educational documents through
  `/api/teacher/materials`.
- `STUDENT` / `PARENT` / `USER`: no upload routes; downloads are limited to
  published content they are allowed to see.

`SUPABASE_SERVICE_ROLE_KEY` is backend-only and must never appear in a
frontend build. Local development and tests may fall back to
`backend/uploads/materials`; production refuses to start without Supabase
Storage, so documents can never silently land on an ephemeral disk. See
`docs/deployment.md` for setup.
