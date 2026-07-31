# System Architecture

## Three-VM layout

```
Browser (HTTPS)
       │
       ▼
┌──────────────────────────────────┐
│  FE VM — 172.16.1.10             │
│  nginx  :80 / :443               │
│  SSL terminates here             │
│  Forwards every request to BE VM │
└──────────────┬───────────────────┘
               │  HTTP  (internal network)
               ▼
┌──────────────────────────────────┐
│  BE VM — 172.16.1.20             │
│  Docker container  :8080         │
│  FastAPI + Jinja2 + static files │
│  Python, uvicorn                 │
└──────────────┬───────────────────┘
               │  PostgreSQL wire protocol  :5432
               ▼
┌──────────────────────────────────┐
│  DB VM — 172.16.1.30             │
│  PostgreSQL                      │
│  database: asl                   │
└──────────────────────────────────┘
```

---

## How the FE VM connects to the BE VM

The FE VM runs **nginx only** — no application code lives there.
Its sole job is to terminate HTTPS and forward every request to the Docker container on the BE VM.

The nginx config on the FE VM (`/etc/nginx/sites-enabled/asl` or similar) looks like:

```nginx
server {
    listen 80;
    server_name _;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name <hostname>;

    ssl_certificate     /etc/ssl/certs/asl.crt;
    ssl_certificate_key /etc/ssl/private/asl.key;

    location / {
        proxy_pass         http://172.16.1.20:8080;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Real-IP         $remote_addr;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto https;
    }
}
```

> The nginx config is at `nginx/asl.conf` in this repo.
> To deploy a change to it: `scp nginx/asl.conf user@<FE-VM-tailscale>:/etc/nginx/conf.d/asl.conf && ssh user@<FE-VM-tailscale> sudo nginx -s reload`

---

## How the BE VM connects to the DB VM

The FastAPI app reads the `DATABASE_URL` environment variable at startup:

```
postgresql://asluser:<password>@172.16.1.30:5432/asl
```

This variable is passed at `docker run` time — it is never written to the
Dockerfile or to any file in this repo.

The connection is opened in `backend/src/utils/database.py`:

```python
# database.py — every DB call goes through this connection string
conn = psycopg2.connect(os.environ["DATABASE_URL"])
```

---

## How FastAPI serves everything

There is no separate frontend server or build step.
FastAPI (running inside Docker on the BE VM) handles three kinds of requests:

| Request type | Example path | How it's handled |
|---|---|---|
| Page (HTML) | `GET /navigation` | Jinja2 template rendered server-side → `src/templates/navigation.html` |
| Static asset | `GET /static/scripts/navigation.js` | File served from `src/static/` baked into the Docker image |
| API call | `POST /upload`, `GET /db/appointments` | FastAPI route handler returns JSON |

Registered in `backend/src/api.py`:

```python
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")  # CSS, JS, images

app.include_router(pages_router)        # GET / → renders index.html, etc.
app.include_router(auth_router)         # POST /login, GET /logout
app.include_router(upload_router)       # POST /upload (Excel ingestion)
app.include_router(appointments_router) # GET/POST /db/appointments/...
app.include_router(ai_router)           # POST /ai/...
app.include_router(admin_router)        # GET/POST /admin/...
```

A browser visit to `https://<hostname>/navigation` travels:

```
Browser → nginx (FE VM) → FastAPI (BE VM) → Jinja2 renders navigation.html
                                          → returns full HTML page
Browser renders HTML, then requests /static/scripts/navigation.js
nginx → FastAPI → returns the JS file from the Docker image
JS calls GET /db/appointments → nginx → FastAPI → queries PostgreSQL (DB VM) → returns JSON
```

---

## Running the Docker container (BE VM)

The container is started with all sensitive values passed as env vars:

```bash
docker run -d \
  --network host \
  -e DATABASE_URL="postgresql://asluser:<password>@172.16.1.30:5432/asl" \
  -e SESSION_SECRET="<secret>" \
  -e LLM_BASE_URL="https://bpod1.ai-factory.fastweb.it/v1" \
  -e LLM_API_KEY="<key>" \
  -e LLM_MODEL="Qwen/Qwen3.6-35B-A3B-FP8" \
  asl-backend:latest
```

`--network host` means the container shares the host's network stack, so it
binds directly to `172.16.1.20:8080` and can reach the DB VM at `172.16.1.30`.

---

## Deploying a code change

Static files (JS, CSS, HTML templates) are baked into the Docker image at build time.
Any code change requires:

```bash
# 1. Copy changed files to the BE VM
scp backend/src/static/scripts/navigation.js  user@172.16.1.20:/opt/asl/src/static/scripts/
scp backend/src/templates/navigation.html      user@172.16.1.20:/opt/asl/src/templates/
scp backend/src/utils/database.py              user@172.16.1.20:/opt/asl/src/utils/
scp backend/src/routes/upload.py               user@172.16.1.20:/opt/asl/src/routes/

# 2. Rebuild the image on the BE VM
ssh user@172.16.1.20 "cd /opt/asl && docker build -t asl-backend:latest ."

# 3. Stop the old container and start a new one (with env vars)
ssh user@172.16.1.20 "docker stop asl && docker rm asl"
ssh user@172.16.1.20 "docker run -d --name asl --network host \
  -e DATABASE_URL='...' -e SESSION_SECRET='...' \
  -e LLM_BASE_URL='...' -e LLM_API_KEY='...' -e LLM_MODEL='...' \
  asl-backend:latest"
```

DB schema changes (new columns) are applied automatically on container startup via
`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` in `database.py` — no manual SQL needed.

---

## Repo layout

```
backend/
├── Dockerfile                  # builds the single image deployed on the BE VM
├── src/
│   ├── api.py                  # FastAPI app entry point — wires all routers and static files
│   ├── config.py               # path constants (STATIC_DIR, TEMPLATES_DIR)
│   ├── models.py               # Pydantic request/response models
│   ├── text_to_query.py        # LLM prompt → SQL (AI smart search)
│   ├── routes/
│   │   ├── pages.py            # HTML page routes (renders Jinja2 templates)
│   │   ├── auth.py             # /login, /logout, /change-password
│   │   ├── mfa.py              # email OTP verification (requires SMTP env vars)
│   │   ├── upload.py           # POST /upload — parses Excel, writes to DB
│   │   ├── appointments.py     # GET/POST /db/appointments/...
│   │   ├── ai.py               # POST /ai/... — note extraction, smart search
│   │   ├── admin.py            # GET/POST /admin/users
│   │   └── proxy.py            # GET /agenas-proxy/... — reverse proxy to Agenas dashboard
│   ├── templates/              # Jinja2 HTML templates (baked into Docker image)
│   │   ├── index.html          # login page
│   │   ├── navigation.html     # main appointments view
│   │   ├── upload.html         # Excel upload page
│   │   ├── dashboard.html      # statistics dashboard
│   │   ├── admin_users.html    # user management (admin only)
│   │   └── mfa_verify.html     # OTP entry page
│   ├── static/
│   │   ├── scripts/            # client-side JavaScript (baked into Docker image)
│   │   │   ├── navigation.js   # main page logic: table, filters, search, modals
│   │   │   ├── dashboard.js    # D3 charts
│   │   │   ├── upload.js       # drag-and-drop upload UI
│   │   │   ├── login.js        # login form
│   │   │   └── admin.js        # user management UI
│   │   └── styles/             # CSS (baked into Docker image)
│   └── utils/
│       ├── database.py         # all PostgreSQL access; schema migration on startup
│       ├── auth.py             # password hashing and verification
│       ├── session.py          # signed session cookies
│       ├── email_otp.py        # SMTP OTP sender (unused until SMTP is configured)
│       ├── classifier.py       # no-show probability model
│       └── rate_limit.py       # failed login throttling
```
