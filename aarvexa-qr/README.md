# AARVEXA QR — Restaurant QR Ordering System

Complete, production-ready QR ordering: guests scan a table QR → order from their phone →
reception sees it live → forwards to kitchen → kitchen updates status → everyone stays in sync.
No customer app, no customer login.

**Author:** Sunil Fagoriya (sunilkumarsk2sf@gmail.com)

## Stack
- Backend: Python FastAPI + SQLAlchemy (SQLite for instant local run, PostgreSQL in production)
- Frontend: mobile-first HTML/CSS/JS served by the backend (no build step, fully portable)
- Real-time: WebSockets with auto-reconnect + connection banner
- Auth: Argon2id password hashing, signed session cookie (httpOnly, SameSite=Lax), server-side session revocation, role-based access (admin / reception / kitchen)
- QR: cryptographically random 256-bit table tokens, downloadable/printable PNG QR codes

## Run locally (2 minutes)
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --port 8000
```
Open http://localhost:8000 — first run auto-creates the database and seeds a demo restaurant
(Spice Route Kitchen, 8 tables, 12 menu items).

### Demo logins (change before going live!)
| Role | Email | Password |
|---|---|---|
| Admin / Owner | admin@aarvexa.in | Admin@12345 |
| Reception | reception@aarvexa.in | Reception@123 |
| Kitchen | kitchen@aarvexa.in | Kitchen@123 |

### Self-service setup (har restaurant/hotel khud customize kare)
Open **/setup** — the owner fills restaurant name/details, creates their owner account,
chooses tables (count like T1–T20, or names like Family 1, Garden 1) and pastes the full menu
(one line per item: `Category | Item | Price | veg`). Tables + QR codes + menu are created
instantly and the owner lands in their Admin panel. Later, everything stays customizable
from Admin: bulk-add tables, paste-import/replace the whole menu, edit items/prices,
disable/regenerate QRs, manage staff. Set `ALLOW_PUBLIC_SIGNUP=false` to lock signup
after your own restaurant is set up (single-restaurant installation).

## Try the full flow
1. Login as **Admin** → Tables & QR codes → open/copy a table menu URL (or download its QR).
2. Open that URL on your phone/another tab → add items → Place Order.
3. Login as **Reception** (another tab) → the order appears live → Accept → Forward to Kitchen
   (whole order or selected items).
4. Login as **Kitchen** → mark items Preparing → Ready.
5. Reception sees Ready → Complete. Scan the same QR again → second order is added, first is kept.

## Tests
```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```
16 tests (incl. self-service setup + bulk customize): auth/logout, role permissions, QR menu + invalid token, server-side pricing,
duplicate-order prevention, full reception→kitchen workflow, second order from same table,
cancellation rules, unavailable items, admin CRUD, QR generation/disable, restaurant isolation
(IDOR), SQL-injection/XSS safety, reception add-items + stats, WebSocket real-time event, pages.
See `docs/TEST_REPORT.md`.

## Project structure
```
backend/app/main.py      API, WebSockets, security headers, rate limiting
backend/app/models.py    Database models (restaurants, users, tables, menu, orders, …)
backend/app/security.py  Argon2id hashing, session tokens, QR tokens
backend/app/seed.py      Demo restaurant seed
frontend/                Customer menu + reception + kitchen + admin (single-page app)
tests/                   Automated test suite
docs/                    Deployment, user guide, QR guide, test report, schema.sql
Dockerfile, docker-compose.yml, .env.example
```

## Configuration
Copy `.env.example` values into your host's environment. Key vars: `DATABASE_URL`,
`JWT_SECRET` (long random), `PUBLIC_BASE_URL` (your public HTTPS domain — QR codes point here),
`CORS_ORIGINS`, `COOKIE_SECURE=true` behind HTTPS. See `docs/DEPLOYMENT.md`.

## Security notes
Server-side price calculation (browser prices ignored) · idempotency key per checkout
(no duplicate orders) · duplicate-forward protection · order lifecycle state machine ·
restaurant data isolation on every query · login + ordering rate limits · CSP/security headers ·
parameterized ORM queries · audit log + order status history · uploads validated (type/size).
