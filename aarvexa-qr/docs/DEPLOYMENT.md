# Deployment Guide

## Option A — Docker (recommended, any VPS)
```bash
cp .env.example .env   # edit secrets, PUBLIC_BASE_URL, COOKIE_SECURE
docker compose up -d --build
```
This runs the app + PostgreSQL. Put HTTPS in front (below), then set
`PUBLIC_BASE_URL=https://your-domain` and restart **before printing QR codes**
(QR codes encode this URL permanently).

## Option B — PaaS (Render / Railway / Fly.io / similar)
- Build: `pip install -r requirements.txt`
- Start: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- Add a PostgreSQL add-on; set `DATABASE_URL` from it.
- Set `JWT_SECRET`, `PUBLIC_BASE_URL=https://your-domain`, `COOKIE_SECURE=true`,
  `CORS_ORIGINS=https://your-domain`.
- Note: WebSockets need a host that supports them (all three above do). Free tiers that
  sleep will delay the first request — use a paid/always-on instance for a live restaurant.
  No paid third-party service is required by the app itself.

## HTTPS
Terminate TLS at your host or reverse proxy (Caddy gives automatic Let's Encrypt):
```
your-domain { reverse_proxy localhost:8000 }
```
Then `COOKIE_SECURE=true` enables Secure cookies + HSTS.

## Database & migrations
Tables auto-create on first startup. For later schema changes use Alembic
(`pip install alembic`, autogenerate from `backend.app.models`). Schema reference: `docs/schema.sql`.

## Backup & restore (PostgreSQL)
```bash
pg_dump "$DATABASE_URL" > backup-$(date +%F).sql
psql "$DATABASE_URL" < backup-YYYY-MM-DD.sql
```
Schedule daily; keep uploads/ folder in the same backup.

## Operations
- Health check: `GET /health`
- Logs: stdout (uvicorn + app logger) — ship to your host's log service.
- Scaling note: rate limiting and the WebSocket hub are in-memory, so run **1 worker**
  (default in Dockerfile) or move those to Redis before scaling horizontally.
- Change all demo passwords / create real staff accounts in Admin, then disable demo users.
