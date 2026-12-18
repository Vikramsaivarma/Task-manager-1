# Task Manager API & Web UI

A REST API **with a browser frontend** for managing personal tasks: user registration/login
with JWT authentication, and full CRUD for tasks with deadlines, priorities, status,
filtering, sorting, pagination, and overdue detection.

- **Stack:** Python 3.12, Flask, SQLAlchemy (Flask-SQLAlchemy), Flask-Migrate (Alembic), Marshmallow, PyJWT, Flask-Limiter, flasgger (Swagger UI), Jinja2 templates, pytest
- **Target completion:** March 2027
- **Base URL:** `http://127.0.0.1:5000` — all API endpoints are prefixed with `/api/v1`
- **Web UI:** `http://127.0.0.1:5000/` (login, dashboard, task forms)
- **Interactive docs:** `http://127.0.0.1:5000/docs/` (Swagger UI), spec at `/apispec.json`

---

## 1. Setup

### Prerequisites

- **uv** (recommended): https://docs.astral.sh/uv/ — manages Python 3.12 and dependencies
- Or plain Python 3.12 + pip
- Docker + Docker Compose (only for the Docker/PostgreSQL workflow)

### Install and run (local development)

```bash
# 1. Install dependencies (uv downloads Python 3.12 automatically)
uv sync

# 2. Create your environment file, then edit the secrets
cp .env.example .env
#    -> replace every "replace-with..." placeholder with a random string
#       (32+ characters, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`)

# 3. Create the database and apply migrations
uv run flask --app app:create_app db upgrade

# 4. Start the dev server
uv run flask --app app:create_app run
#    -> Web UI at http://127.0.0.1:5000/ · API docs at http://127.0.0.1:5000/docs/
```

The startup **fails fast** if a secret is missing or still a placeholder — this is
intentional. Never hardcode secrets in source.

### Using the web interface

Start the server (step 4 above) and open **http://127.0.0.1:5000/** in a browser:

1. **Sign up** at `/register` (or **log in** at `/login`)
2. **Dashboard** at `/tasks`: stats cards (total / to do / in progress / done / overdue),
   a **quick-add box** (type a task, press Enter, stay on the dashboard with a toast),
   filters for status, priority, due date and sort order, plus pagination
3. **List ⇄ Board**: the segmented toggle in the page header switches between the
   list view and a three-column **Kanban board** (To do / In progress / Done) —
   drag cards between columns or use the ← → buttons (no JS required); filters
   apply to both views and survive the switch
4. **Create / edit** tasks — title, description, status, priority, due date (UTC)
5. **One-click done**: the circle on the left of each task toggles completion
6. **Log out** from the navbar; flash messages appear as auto-dismissing toasts

The UI is plain server-rendered Jinja2 — nothing extra to build or install. It stores
the same JWT pair in HttpOnly cookies (so page scripts can't read them) and shares every
account and task with the API: the API keeps using `Authorization: Bearer` headers, the
browser uses cookies, both talk to the same database.

### Using pip instead of uv

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # macOS/Linux
pip install -e .              # runtime dependencies from pyproject.toml
pip install pytest pytest-cov ruff pre-commit   # dev tools
```

---

## 2. Environment variables

All configuration comes from environment variables (loaded from `.env` via
python-dotenv). `.env` is git-ignored; `.env.example` is the committed template.

| Variable | Required | Default | Description |
|---|---|---|---|
| `FLASK_ENV` | no | `development` | `development`, `testing`, or `production` |
| `SECRET_KEY` | **yes** | — | Flask secret (sessions/signing). ≥32 random bytes |
| `JWT_SECRET_KEY` | **yes** | — | HS256 signing key for JWTs. ≥32 random bytes, different from `SECRET_KEY` |
| `DATABASE_URL` | no | `sqlite:///taskmanager.db` | SQLAlchemy URL. Postgres: `postgresql+psycopg://user:pass@host:5432/db`; plain `postgresql://` / `postgres://` URIs are normalised to the psycopg 3 driver. Production rejects missing/SQLite URLs |
| `JWT_ACCESS_TOKEN_MINUTES` | no | `15` | Access token lifetime (minutes) |
| `JWT_REFRESH_TOKEN_DAYS` | no | `7` | Refresh token lifetime (days) |
| `AUTH_RATE_LIMIT` | no | `5 per minute` | Rate limit for `/auth/register` and `/auth/login` (per IP) |
| `RATELIMIT_STORAGE_URI` | no | `memory://` | Flask-Limiter storage (use Redis in multi-process production) |
| `PASSWORD_HASH_METHOD` | no | `pbkdf2:sha256` | Werkzeug password hasher spec (tests use `pbkdf2:sha256:1000` for speed) |
| `TRUST_PROXY_HEADERS` | no | off (`true` in production) | Trust one hop of `X-Forwarded-*` headers (Vercel edge / nginx) via `ProxyFix` |
| `LOG_LEVEL` | no | `INFO` | Logging level (applied to the Flask logger) |

Security rules enforced at startup: placeholders (`replace-with...`, `change-me...`)
are always rejected; `dev-only...` and `test-...` keys are additionally rejected when
`FLASK_ENV=production`; production also requires `SECRET_KEY` and `JWT_SECRET_KEY` to be
different values and `DATABASE_URL` to point to PostgreSQL (SQLite is development-only).
Every response also carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`
and `Referrer-Policy: strict-origin-when-cross-origin`.

---

## 3. Running tests and linting

```bash
uv run pytest                 # 177 tests + coverage report (gate ≥ 80%, currently ~99.9%)
uv run pytest tests/test_auth.py -k login   # run one file / filter
uv run ruff check .           # lint
uv run ruff format .          # format
uv run pre-commit install     # run ruff automatically on every git commit
```

Tests use an in-memory SQLite database and a fresh app per test; rate limits are
raised in the test config so normal tests never trip them (a dedicated test file
lowers the limit to prove 429 works).

---

## 4. Deploying: Docker & Vercel

### Docker

```bash
cp .env.example .env      # once — compose reads SECRET_KEY / JWT_SECRET_KEY from it
docker compose up --build
# web  -> http://127.0.0.1:5000 (gunicorn, migrations applied on start)
# db   -> PostgreSQL 16 on internal network, volume `pgdata`
docker compose down        # stop (data persists)
docker compose down -v     # stop and delete the database volume
```

Notes:
- `docker-compose.yml` passes secrets from your `.env` — nothing is hardcoded.
- Local Docker runs with `FLASK_ENV=development` by default. For production set
  `FLASK_ENV=production` **and** real 32+ byte secrets (dev-only keys are rejected).
- The Dockerfile installs exactly `uv.lock` (production deps only) and calls the
  pre-built `.venv` directly at runtime — no `uv run`, so container starts never
  re-resolve dependencies or download dev tools. On start it runs
  `flask db upgrade`, then serves with gunicorn (2 workers).
- With 2 workers the in-memory rate limiter keeps per-process counters; set
  `RATELIMIT_STORAGE_URI=redis://...` for shared limits in production.
- Both services use `restart: unless-stopped` and have healthchecks: `db` via
  `pg_isready`, `web` via the `/api/v1/health` endpoint (docker compose ps → healthy).

### Vercel (serverless, Flask preset)

`wsgi.py` exposes the module-level `app` that Vercel's Flask preset looks for, and
`pyproject.toml` pins it explicitly:

```toml
[tool.vercel]
entrypoint = "wsgi:app"
```

Vercel installs the locked dependencies from `pyproject.toml` / `uv.lock` and runs the
whole Flask app as one Python Function (no build command needed; `.python-version` 3.12).

1. Import the GitHub repository in Vercel (Framework Preset: **Flask**; leave Build
   Command and Output Directory empty).
2. Add these **Environment Variables** (Project Settings → Environment Variables) for
   Production and Preview. Generate two *different* secrets with
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`:

   | Variable | Value |
   |---|---|
   | `FLASK_ENV` | `production` |
   | `SECRET_KEY` | random string A |
   | `JWT_SECRET_KEY` | random string B (must differ from A) |
   | `DATABASE_URL` | PostgreSQL URI, e.g. Supabase session pooler `postgresql+psycopg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres` |

   Optional: `JWT_ACCESS_TOKEN_MINUTES`, `JWT_REFRESH_TOKEN_DAYS`, `AUTH_RATE_LIMIT`,
   `LOG_LEVEL`, `RATELIMIT_STORAGE_URI`, `TRUST_PROXY_HEADERS` (defaults to `true` in
   production).
3. Make sure the schema exists on that database (one-time, from your machine with that
   `DATABASE_URL` in `.env`): `uv run flask --app wsgi db upgrade`. Migrations are not
   run automatically on Vercel.
4. Deploy. Verify `https://<project>.vercel.app/api/v1/health` → `{"status":"ok"}`, then
   open `/` (web UI) and `/docs/` (Swagger UI).

Vercel-specific behaviour:
- **PostgreSQL is required.** The serverless filesystem is ephemeral/read-only, so the
  production config refuses to start when `DATABASE_URL` is missing or points to SQLite.
- **Paste the Supabase URI as-is.** `postgresql://...` and `postgres://...` are rewritten
  automatically to `postgresql+psycopg://...` (the psycopg 3 driver this app ships), so
  the raw connection string from the Supabase dashboard works.
- **Self-diagnosing config errors.** Missing/placeholder/identical secrets or an invalid
  `DATABASE_URL` don't produce an opaque crash: every request returns a plain-text 500
  page starting with `Task Manager is not configured correctly:` followed by the exact
  variable to fix (variable names only, never secret values). Fix the Vercel env var and
  redeploy. If instead Vercel itself shows `FUNCTION_INVOCATION_FAILED` / "A server error
  has occurred", open Vercel → Deployments → Functions/Runtime logs for the traceback.
- `wsgi.py` defaults to the production config when `FLASK_ENV` is not set; locally it
  still reads `FLASK_ENV` from `.env` (usually `development`).
- In production `ProxyFix` trusts one hop of `X-Forwarded-*` headers, so behind Vercel's
  TLS edge `request.is_secure` is true (cookies get `Secure`) and the rate limiter sees
  the real client IP. Set `TRUST_PROXY_HEADERS=false` only if clients reach Flask directly.
- Default `RATELIMIT_STORAGE_URI=memory://` means per-function-instance counters; set a
  Redis URL for shared limits across instances.
- `/static/...` files are served by the Flask function; move them to a root `public/`
  folder later if you want Vercel's CDN to serve them instead.

---

## 5. API reference (curl examples for every endpoint)

Common flags: `-H "Content-Type: application/json"` and, where marked 🔒,
`-H "Authorization: Bearer $TOKEN"`.

Set a shell variable once per session:

```bash
BASE=http://127.0.0.1:5000/api/v1
```

### 5.1 Health — `GET /health` 🔓

```bash
curl $BASE/health
# {"status":"ok"}
```

### 5.2 Register — `POST /auth/register` 🔓 (rate limited)

```bash
curl -X POST $BASE/auth/register -H "Content-Type: application/json" \
  -d '{"username":"alice","email":"alice@example.com","password":"password123"}'
# 201 {"id":1,"username":"alice","email":"alice@example.com","created_at":"..."}
# 409 duplicate email/username · 422 weak password / bad email / missing fields
# 429 too many attempts
```

Rules: username 3–80 chars (unique), email valid + unique (stored lowercase),
password ≥ 8 chars (stored only as a PBKDF2-SHA256 hash).

### 5.3 Login — `POST /auth/login` 🔓 (rate limited)

```bash
curl -X POST $BASE/auth/login -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","password":"password123"}'
# 200 {"access_token":"...","refresh_token":"...","token_type":"Bearer","expires_in":900}
# 401 invalid email or password (same message for both — no account enumeration)
```

Save the tokens:

```bash
TOKEN=$(curl -s -X POST $BASE/auth/login -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","password":"password123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
```

### 5.4 Refresh — `POST /auth/refresh` 🔓

```bash
curl -X POST $BASE/auth/refresh -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"$REFRESH\"}"
# 200 {"access_token":"...","token_type":"Bearer","expires_in":900}
# 401 expired / invalid / wrong-type token · 422 missing token
```

### 5.5 Current user — `GET /me` 🔒

```bash
curl $BASE/me -H "Authorization: Bearer $TOKEN"
# 200 {"id":1,"username":"alice","email":"alice@example.com","created_at":"..."}
# 401 missing / expired / garbage token
```

### 5.6 List tasks — `GET /tasks` 🔒

```bash
# all my tasks (page 1, 20 per page)
curl "$BASE/tasks" -H "Authorization: Bearer $TOKEN"

# filter + sort + paginate
curl "$BASE/tasks?status=todo&priority=urgent&overdue=true&sort=due_date&page=1&per_page=10" \
  -H "Authorization: Bearer $TOKEN"
# 200 {"items":[...],"page":1,"per_page":10,"total":42,"pages":5}
# 400 invalid query param · 401 unauthenticated
```

| Query param | Values | Default |
|---|---|---|
| `page` | ≥ 1 | `1` |
| `per_page` | 1–100 | `20` |
| `status` | `todo`, `in_progress`, `done` | all |
| `priority` | `low`, `medium`, `high`, `urgent` | all |
| `overdue` | `true` / `false` | both |
| `sort` | `created_at`, `updated_at`, `due_date`, `priority` (prefix `-` for descending) | `-created_at` |

Sorting notes: `due_date` sorts **nulls last** in both directions; `priority`
ascending means urgent first.

### 5.7 Create task — `POST /tasks` 🔒

```bash
curl -X POST $BASE/tasks -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Write tests","description":"cover every endpoint","status":"todo","priority":"high","due_date":"2027-03-01T10:30:00Z"}'
# 201 {"id":1,"title":"Write tests",...,"is_overdue":false,"created_at":"..."}
# 422 missing title / invalid status, priority or due_date · 401 unauthenticated
```

Only `title` is required. Defaults: `status=todo`, `priority=medium`,
`due_date=null`. `due_date` accepts ISO 8601; naive timestamps are treated as UTC,
everything is stored and returned in UTC (`...Z`).

### 5.8 Get task — `GET /tasks/<id>` 🔒

```bash
curl $BASE/tasks/1 -H "Authorization: Bearer $TOKEN"
# 200 {...} · 401 unauthenticated · 404 missing OR owned by another user
```

### 5.9 Update task — `PATCH /tasks/<id>` 🔒

```bash
# partial update: only the fields you send are changed
curl -X PATCH $BASE/tasks/1 -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"status":"in_progress","due_date":"2027-03-02T09:00:00Z"}'
# 200 updated task

# clear the deadline
curl -X PATCH $BASE/tasks/1 -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"due_date":null}'
# 200 {"due_date":null,...}

# 422 unknown field (e.g. "titel") or invalid value · 404 missing/foreign · 401 unauthenticated
```

### 5.10 Delete task — `DELETE /tasks/<id>` 🔒

```bash
curl -X DELETE $BASE/tasks/1 -H "Authorization: Bearer $TOKEN"
# 204 (no body) — soft delete: the row is kept, but it disappears from
# GET, LIST, and any other user's attempts return 404.
# 404 missing/foreign · 401 unauthenticated
```

---

## 6. Error format

Every error uses the same envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Validation failed.",
    "details": {"title": ["Shorter than maximum length of 200."]}
  }
}
```

| Status | Meaning |
|---|---|
| 200 / 201 / 204 | OK / created / no content |
| 400 | Bad query parameter (page, sort, filters…) |
| 401 | Missing, invalid, expired or wrong-type token; bad credentials |
| 403 | Reserved (not currently returned) |
| 404 | Not found — **including another user's task id** (no existence leak) |
| 409 | Conflict (email/username already registered) |
| 405 | Method not allowed |
| 422 | Request body failed validation (per-field details) |
| 429 | Rate limit exceeded (register/login) |
| 500 | Unexpected server error |

---

## 7. Project structure

```
backstudent/
├── app/
│   ├── __init__.py          # create_app factory, Swagger config, error handlers
│   ├── config.py            # development / testing / production configs
│   ├── extensions.py        # db, migrate, limiter
│   ├── http.py              # standard error response helper
│   ├── exceptions.py        # ServiceError hierarchy (409/401/404/400)
│   ├── security.py          # @login_required (JWT → g.current_user)
│   ├── blueprints/          # HTTP layer: API (auth, users, tasks, health) + web pages
│   ├── services/            # business logic: auth, token, task services
│   ├── schemas/             # Marshmallow validation/serialization (+ UTCDateTime)
│   ├── models/              # User, Task, Status, Priority
│   ├── templates/           # Jinja2 pages: base layout, auth, tasks, errors
│   └── static/              # style.css (modern light theme) + app.js
├── wsgi.py                  # WSGI entrypoint for Vercel (`app = create_app(...)`)
├── migrations/              # Alembic versions (never edit by hand)
├── tests/                   # pytest suite — one+ test per endpoint
├── Dockerfile / docker-compose.yml / .dockerignore
├── pyproject.toml / uv.lock / .python-version
├── .env.example             # env template (real .env is git-ignored)
├── .pre-commit-config.yaml  # ruff on commit
├── ARCHITECTURE_AND_DEVELOPMENT.txt  # complete architecture + development + iteration log
└── README.md
```

Architecture rules:
- **Thin handlers:** blueprints parse/validate HTTP input and return responses;
  all business logic lives in `app/services/`.
- **ORM only:** no raw SQL anywhere — everything goes through SQLAlchemy.
- **Ownership:** every task query is filtered by `user_id`; a foreign task id
  returns **404**, identical to a missing id.
- **Soft delete:** `deleted_at` is stamped, never a hard DELETE; listings exclude
  soft-deleted rows.
- **Overdue is derived**, never stored: `due_date < now(UTC)` and `status != done`
  — so it can never go stale.
- **Passwords:** PBKDF2-SHA256 with per-password salt; plain text never stored,
  never logged, never returned.

---

## 8. Database & migrations

- Development: SQLite (`instance/taskmanager.db`, git-ignored)
- Production/Docker: PostgreSQL 16 (`psycopg` driver installed)

```bash
uv run flask --app app:create_app db migrate -m "describe change"  # generate
uv run flask --app app:create_app db upgrade                      # apply
uv run flask --app app:create_app db downgrade -1                 # revert one step
```

Schema changes: edit `app/models/`, run `db migrate`, commit the new file under
`migrations/versions/`.

### Using Supabase (hosted PostgreSQL)

1. Supabase Dashboard → project → **Project Settings (gear) → Data → Connection string → URI**
2. Choose the **Session pooler** option (IPv4). Avoid the **direct connection**
   (`db.<project-ref>.supabase.co:5432`) — it is IPv6-only and fails on networks
   without IPv6.
3. Put it in `.env`, changing the scheme to include the driver and URL-encoding
   special characters in the password (`@` → `%40`, `#` → `%23`, `:` → `%3A`):

   ```ini
   DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```

4. Create the tables: `uv run flask --app app:create_app db upgrade`

Notes: the pooler username must be `postgres.<project-ref>` (plain `postgres`
fails with `no tenant identifier`). If authentication fails, reset the database
password under **Project Settings → Data → Database → Reset database password**.
Tests keep using in-memory SQLite regardless of `DATABASE_URL`.

---

## 9. Milestones (target: March 2027)

| Phase | Status | Contents |
|---|---|---|
| 1 | ✅ done | Project setup, config, app factory, models, migrations |
| 2 | ✅ done | Auth: register, login, JWT access+refresh, protected routes, `/me` |
| 3 | ✅ done | Task CRUD, ownership, deadlines, priorities, filters, sorting, pagination, overdue |
| 4 | ✅ done | Validation, unified error handling, rate limiting, Swagger/OpenAPI docs |
| 5 | ✅ done | Tests (≥80% coverage), Docker + compose, this README |
| 6 | ✅ done | Server-rendered web UI: modern light theme, dashboard, quick-add, Kanban board |
| 7 | ✅ done | Hardening iteration: lazy-load fix, Docker boot fix, update whitelist, 129 tests / 99% coverage, `ARCHITECTURE_AND_DEVELOPMENT.txt` |
| 8 | ✅ done | Five check passes: JWT subject validation, timing-safe login, registration race → 409, security headers, API body/param guards, board/JS fixes, enforced coverage gate, compose healthchecks (156 tests / 99.9%) |
| 9 | ✅ done | Vercel/serverless deploy: root `wsgi.py` + `[tool.vercel]` entrypoint, production requires PostgreSQL `DATABASE_URL` (accepts `postgres://` / `postgresql://` URIs), self-diagnosing config errors, `ProxyFix` behind trusted proxies (177 tests / 99.9%) |

Remaining before March 2027 (suggested, not yet scoped):
- CI pipeline (run pytest + ruff on push)
- Redis-backed rate limiting for multi-process/production
- Optional: email verification, password reset, refresh-token revocation list
- Production deployment (cloud target TBD) and TLS/reverse-proxy config
