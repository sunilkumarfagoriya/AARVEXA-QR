# Test Report — AARVEXA QR
Executed locally with pytest (FastAPI TestClient, SQLite test DB) + a live uvicorn smoke test.

## Results: 16 passed, 0 failed
| # | Test | Covers |
|---|---|---|
| 1 | health + security headers | /health, CSP, nosniff |
| 2 | admin login/logout, bad password | Argon2id verify, session revocation |
| 3 | unauthorized + role permissions | 401 unauthenticated; kitchen/reception blocked from admin (403) |
| 4 | QR menu + invalid token | correct table/menu; guessed token 404 |
| 5 | server-side pricing + duplicates | browser-sent price ignored; same idempotency key = same order |
| 6 | full workflow | order → reception → accept → forward selected → kitchen preparing/ready → complete → customer tracking → 2nd order same table kept separately |
| 7 | cancel reason + transitions | reason required; illegal status jump rejected |
| 8 | unavailable item + admin CRUD | unavailable rejected; menu change live immediately |
| 9 | QR generation + disable | PNG QR, ≥32-char token, disabled table 404 |
| 10 | restaurant isolation (IDOR) | other restaurant sees no orders; direct order access 404 |
| 11 | SQL injection / XSS inputs | login injection fails; script note stored as text, frontend escapes |
| 12 | reception add-items + stats | totals recalculated; dashboard counts |
| 13 | WebSocket real-time | reception socket receives order_created event live |
| 15 | self-service setup | new restaurant owner creates account+6 tables+menu via /setup API, sees only own data, QR opens own menu, duplicate email 409 |
| 16 | bulk customize | bulk tables (labels + prefix/count, duplicates skipped), menu paste-import + replace, bad line rejected, kitchen blocked |
| 14 | frontend pages | /, /login, /reception, /kitchen, /admin, /m/{token}, JS/CSS served |

Live smoke test (uvicorn): /health ok, admin login ok, overview = 12 items / 8 tables,
public menu for Table T1 ok, customer + reception pages HTTP 200. JS syntax checked with node.

## Issues found & fixed during testing
- Reception "add items" originally depended on an admin-only endpoint → added staff menu
  endpoint (`GET /api/menu/items`, admin+reception) and rewired the UI.
- Deprecated FastAPI `on_event` startup → migrated to lifespan handler.

## Known limitations (honest)
- Rate limiting + WebSocket hub are in-memory → run 1 worker, or add Redis to scale out.
- No payment gateway (pay-at-counter model, as specified); add Razorpay/Stripe later if needed.
- No password-reset email flow (admin resets by recreating/disabling accounts).
- Item delete is a soft-delete (marked unavailable) to preserve order history.
- Mobile/desktop responsiveness is via responsive CSS (checked in code + page tests),
  not a device-lab run.
