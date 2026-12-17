import os, io, re, secrets, time, logging
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from .database import Base, engine, get_db, SessionLocal
from . import models
from .security import hash_password, verify_password, create_token, decode_token, new_qr_token, TOKEN_TTL

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("aarvexa")
BASE_DIR = Path(__file__).resolve().parents[2]
FRONTEND = BASE_DIR / "frontend"
UPLOADS = BASE_DIR / "uploads"; UPLOADS.mkdir(exist_ok=True)
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

from contextlib import asynccontextmanager
@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    from .seed import seed_if_empty
    seed_if_empty()
    log.info("AARVEXA QR started")
    yield
app = FastAPI(title="AARVEXA QR", version="1.0.0", docs_url="/api/docs", lifespan=lifespan)
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8000").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Content-Type", "Authorization"])

# ---------- rate limiting (in-memory; use Redis behind multiple workers) ----------
_hits = defaultdict(list)
def rate_limit(key: str, limit: int, window: int = 60):
    now_t = time.time()
    _hits[key] = [t for t in _hits[key] if now_t - t < window]
    if len(_hits[key]) >= limit:
        raise HTTPException(429, "Too many requests. Please wait and try again.")
    _hits[key].append(now_t)

@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self' ws: wss:; frame-ancestors 'none'")
    if COOKIE_SECURE:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp

# ---------- WebSocket hub ----------
class Hub:
    def __init__(self):
        self.clients = []  # (websocket, restaurant_id, role)
    async def connect(self, ws, restaurant_id, role):
        await ws.accept(); self.clients.append((ws, restaurant_id, role))
    def disconnect(self, ws):
        self.clients = [c for c in self.clients if c[0] is not ws]
    async def broadcast(self, restaurant_id, event):
        dead = []
        for ws, rid, role in list(self.clients):
            if rid == restaurant_id:
                try:
                    await ws.send_json(event)
                except Exception:
                    dead.append(ws)
        for ws in dead:
            self.disconnect(ws)
hub = Hub()

# ---------- helpers ----------
def audit(db, restaurant_id, actor, action, detail=""):
    db.add(models.AuditLog(restaurant_id=restaurant_id, actor=actor, action=action, detail=str(detail)[:500]))

def esc(s):  # stored as-is; frontend escapes on render. Strip control chars here.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "").strip()

def current_user(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("aarvexa_session") or ""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:]
    data = decode_token(token) if token else None
    if not data:
        raise HTTPException(401, "Please log in.")
    sess = db.query(models.SessionRecord).filter_by(jti=data["jti"]).first()
    if not sess or sess.revoked:
        raise HTTPException(401, "Session expired. Please log in again.")
    user = db.get(models.User, data["sub"])
    if not user or not user.is_active:
        raise HTTPException(401, "Account is inactive.")
    return user

def require(*roles):
    def dep(user=Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "You do not have permission for this action.")
        return user
    return dep

def order_dict(o: models.Order):
    return {
        "id": o.id, "order_number": o.order_number, "status": o.status,
        "table_label": o.table.label if o.table else "", "table_id": o.table_id,
        "customer_name": o.customer_name, "special_instructions": o.special_instructions,
        "subtotal": round(o.subtotal, 2), "tax_amount": round(o.tax_amount, 2), "total": round(o.total, 2),
        "cancel_reason": o.cancel_reason, "source": o.source,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "items": [{"id": i.id, "menu_item_id": i.menu_item_id, "name": i.name_snapshot,
                   "price": i.price_snapshot, "quantity": i.quantity,
                   "customization": i.customization, "notes": i.notes,
                   "kitchen_status": i.kitchen_status,
                   "line_total": round(i.price_snapshot * i.quantity, 2)} for i in o.items],
    }

def set_status(db, order, new_status, actor, note=""):
    old = order.status
    order.status = new_status
    db.add(models.OrderStatusHistory(order_id=order.id, old_status=old, new_status=new_status,
                                     changed_by=actor, note=note))

TRANSITIONS = {
    "new": {"accepted", "sent_to_kitchen", "cancelled"},
    "accepted": {"sent_to_kitchen", "cancelled"},
    "sent_to_kitchen": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"completed"},
    "completed": set(), "cancelled": set(),
}

def table_by_token(db, token):
    t = db.query(models.RestaurantTable).filter_by(qr_token=token, is_active=True).first()
    if not t:
        raise HTTPException(404, "This QR code is invalid or has been disabled. Please ask restaurant staff for help.")
    r = db.get(models.Restaurant, t.restaurant_id)
    if not r or not r.is_active:
        raise HTTPException(404, "This restaurant is not accepting orders right now.")
    return t, r

def recalc(db, order, restaurant):
    order.subtotal = round(sum(i.price_snapshot * i.quantity for i in order.items), 2)
    order.tax_amount = round(order.subtotal * restaurant.tax_rate / 100, 2)
    order.total = round(order.subtotal + order.tax_amount, 2)

# ---------- schemas ----------
class LoginIn(BaseModel):
    email: str; password: str
class OrderItemIn(BaseModel):
    menu_item_id: int; quantity: int = Field(ge=1, le=50)
    customization: str = ""; notes: str = ""
class PlaceOrderIn(BaseModel):
    token: str; client_order_id: str = Field(min_length=8, max_length=80)
    customer_name: str = ""; special_instructions: str = ""
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)
class StatusIn(BaseModel):
    status: str; reason: str = ""
class ForwardIn(BaseModel):
    item_ids: list[int] | None = None
class AddItemsIn(BaseModel):
    items: list[OrderItemIn] = Field(min_length=1)
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); sort_order: int = 0
class ItemIn(BaseModel):
    category_id: int; name: str = Field(min_length=1, max_length=160)
    description: str = ""; price: float = Field(ge=0, le=100000)
    image_url: str = ""; is_veg: bool = True; is_available: bool = True
    customizations: str = ""
class TableIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
class UserIn(BaseModel):
    name: str; email: str; password: str = Field(min_length=8); role: str
    @field_validator("role")
    @classmethod
    def check_role(cls, v):
        if v not in ("admin", "reception", "kitchen"):
            raise ValueError("role must be admin, reception or kitchen")
        return v
class RestaurantIn(BaseModel):
    name: str; description: str = ""; address: str = ""; phone: str = ""
    logo_url: str = ""; tax_rate: float = Field(default=5.0, ge=0, le=50)

# ---------- public / customer ----------
@app.get("/health")
def health():
    return {"status": "ok", "service": "AARVEXA QR"}

@app.get("/api/public/menu/{token}")
def public_menu(token: str, db: Session = Depends(get_db)):
    table, r = table_by_token(db, token)
    cats = db.query(models.Category).filter_by(restaurant_id=r.id, is_active=True).order_by(models.Category.sort_order).all()
    items = db.query(models.MenuItem).filter_by(restaurant_id=r.id).all()
    return {
        "restaurant": {"name": r.name, "logo_url": r.logo_url, "description": r.description,
                       "address": r.address, "phone": r.phone, "currency": r.currency, "tax_rate": r.tax_rate},
        "table_label": table.label,
        "categories": [{"id": c.id, "name": c.name} for c in cats],
        "items": [{"id": i.id, "category_id": i.category_id, "name": i.name, "description": i.description,
                   "price": i.price, "image_url": i.image_url, "is_veg": i.is_veg,
                   "is_available": i.is_available,
                   "customizations": [x.strip() for x in i.customizations.split(",") if x.strip()]} for i in items],
    }

@app.post("/api/public/orders")
async def place_order(body: PlaceOrderIn, request: Request, db: Session = Depends(get_db)):
    rate_limit(f"order:{request.client.host if request.client else 'x'}", 30)
    table, r = table_by_token(db, body.token)
    existing = db.query(models.Order).filter_by(client_order_id=body.client_order_id).first()
    if existing:  # idempotent: duplicate submit / reconnect returns the same order
        if existing.table_id != table.id:
            raise HTTPException(409, "Duplicate order reference.")
        return {"order": order_dict(existing), "duplicate": True}
    order = models.Order(restaurant_id=r.id, table_id=table.id, order_number="pending",
                         client_order_id=body.client_order_id, customer_name=esc(body.customer_name)[:120],
                         special_instructions=esc(body.special_instructions)[:500], status="new", source="qr")
    db.add(order); db.flush()
    for line in body.items:
        item = db.query(models.MenuItem).filter_by(id=line.menu_item_id, restaurant_id=r.id).first()
        if not item:
            db.rollback(); raise HTTPException(400, "One of the selected items is no longer on the menu.")
        if not item.is_available:
            db.rollback(); raise HTTPException(400, f"'{item.name}' is currently unavailable. Please remove it and try again.")
        # Server-side price only — browser-sent prices are never accepted.
        db.add(models.OrderItem(order_id=order.id, menu_item_id=item.id, name_snapshot=item.name,
                                price_snapshot=item.price, quantity=line.quantity,
                                customization=esc(line.customization)[:300], notes=esc(line.notes)[:500]))
    db.flush(); db.refresh(order)
    recalc(db, order, r)
    order.order_number = f"AQR-{datetime.now(timezone.utc):%Y%m%d}-{order.id:05d}"
    set_status(db, order, "new", "customer")
    audit(db, r.id, "customer", "order_placed", order.order_number)
    db.commit(); db.refresh(order)
    await hub.broadcast(r.id, {"type": "order_created", "order": order_dict(order)})
    return {"order": order_dict(order), "duplicate": False}

@app.get("/api/public/orders/{order_number}")
def track_order(order_number: str, token: str, db: Session = Depends(get_db)):
    table, r = table_by_token(db, token)
    o = db.query(models.Order).filter_by(order_number=order_number, table_id=table.id).first()
    if not o:
        raise HTTPException(404, "Order not found for this table.")
    return {"order": order_dict(o)}

# ---------- auth ----------
@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    rate_limit(f"login:{request.client.host if request.client else 'x'}:{body.email.lower()}", 10, 300)
    user = db.query(models.User).filter_by(email=body.email.strip().lower()).first()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password.")
    jti = secrets.token_urlsafe(24)
    db.add(models.SessionRecord(jti=jti, user_id=user.id,
                                expires_at=datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL)))
    audit(db, user.restaurant_id, user.email, "login"); db.commit()
    token = create_token(user, jti)
    response.set_cookie("aarvexa_session", token, httponly=True, samesite="lax",
                        secure=COOKIE_SECURE, max_age=TOKEN_TTL, path="/")
    return {"user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}, "token": token}

@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), user=Depends(current_user)):
    token = request.cookies.get("aarvexa_session", "")
    data = decode_token(token)
    if data:
        sess = db.query(models.SessionRecord).filter_by(jti=data["jti"]).first()
        if sess:
            sess.revoked = True; db.commit()
    response.delete_cookie("aarvexa_session", path="/")
    return {"ok": True}

@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return {"user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}}

# ---------- staff: orders ----------
@app.get("/api/dashboard/stats")
def stats(db: Session = Depends(get_db), user=Depends(require("admin", "reception"))):
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    q = db.query(models.Order).filter(models.Order.restaurant_id == user.restaurant_id,
                                      models.Order.created_at >= today)
    orders = q.all()
    count = lambda s: sum(1 for o in orders if o.status == s)
    return {"total_today": len(orders), "new": count("new"), "sent_to_kitchen": count("sent_to_kitchen"),
            "preparing": count("preparing"), "ready": count("ready"), "completed": count("completed"),
            "cancelled": count("cancelled"), "revenue_today": round(sum(o.total for o in orders if o.status != "cancelled"), 2)}

@app.get("/api/orders")
def list_orders(status: str = "", db: Session = Depends(get_db), user=Depends(require("admin", "reception", "kitchen"))):
    q = db.query(models.Order).filter_by(restaurant_id=user.restaurant_id)
    if status:
        q = q.filter_by(status=status)
    return {"orders": [order_dict(o) for o in q.order_by(models.Order.id.desc()).limit(200).all()]}

def get_own_order(db, user, order_id):
    o = db.query(models.Order).filter_by(id=order_id, restaurant_id=user.restaurant_id).first()
    if not o:
        raise HTTPException(404, "Order not found.")
    return o

@app.get("/api/orders/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db), user=Depends(require("admin", "reception", "kitchen"))):
    return {"order": order_dict(get_own_order(db, user, order_id))}

@app.patch("/api/orders/{order_id}/status")
async def update_status(order_id: int, body: StatusIn, db: Session = Depends(get_db),
                        user=Depends(require("admin", "reception", "kitchen"))):
    order = get_own_order(db, user, order_id)
    if user.role == "kitchen" and body.status not in ("preparing", "ready"):
        raise HTTPException(403, "Kitchen staff can only mark orders Preparing or Ready.")
    if body.status == order.status:
        return {"order": order_dict(order)}
    if body.status not in TRANSITIONS.get(order.status, set()):
        raise HTTPException(400, f"Cannot move an order from '{order.status}' to '{body.status}'.")
    if body.status == "cancelled":
        if not body.reason.strip():
            raise HTTPException(400, "A cancellation reason is required.")
        order.cancel_reason = esc(body.reason)
    set_status(db, order, body.status, user.email, body.reason)
    audit(db, user.restaurant_id, user.email, "order_status", f"{order.order_number} -> {body.status}")
    db.commit(); db.refresh(order)
    await hub.broadcast(user.restaurant_id, {"type": "order_updated", "order": order_dict(order)})
    return {"order": order_dict(order)}

@app.post("/api/orders/{order_id}/forward")
async def forward(order_id: int, body: ForwardIn, db: Session = Depends(get_db),
                  user=Depends(require("admin", "reception"))):
    order = get_own_order(db, user, order_id)
    if order.status in ("completed", "cancelled"):
        raise HTTPException(400, "This order is closed and cannot be forwarded.")
    targets = [i for i in order.items if body.item_ids is None or i.id in body.item_ids]
    if not targets:
        raise HTTPException(400, "Select at least one item to forward.")
    forwarded = 0
    for item in targets:
        if item.kitchen_status != "pending":
            continue  # duplicate-forward protection
        item.kitchen_status = "forwarded"; item.forwarded_at = datetime.now(timezone.utc)
        db.add(models.KitchenForward(order_id=order.id, order_item_id=item.id, forwarded_by=user.email))
        forwarded += 1
    if forwarded == 0:
        raise HTTPException(409, "These items have already been sent to the kitchen.")
    if order.status in ("new", "accepted"):
        set_status(db, order, "sent_to_kitchen", user.email)
    audit(db, user.restaurant_id, user.email, "forward_to_kitchen", order.order_number)
    db.commit(); db.refresh(order)
    await hub.broadcast(user.restaurant_id, {"type": "kitchen_order", "order": order_dict(order)})
    return {"order": order_dict(order), "forwarded_items": forwarded}

@app.post("/api/orders/{order_id}/items")
async def add_items(order_id: int, body: AddItemsIn, db: Session = Depends(get_db),
                    user=Depends(require("admin", "reception"))):
    order = get_own_order(db, user, order_id)
    if order.status in ("completed", "cancelled"):
        raise HTTPException(400, "Cannot add items to a closed order. Create a new order instead.")
    r = db.get(models.Restaurant, user.restaurant_id)
    for line in body.items:
        item = db.query(models.MenuItem).filter_by(id=line.menu_item_id, restaurant_id=r.id).first()
        if not item or not item.is_available:
            raise HTTPException(400, "Selected item is unavailable.")
        db.add(models.OrderItem(order_id=order.id, menu_item_id=item.id, name_snapshot=item.name,
                                price_snapshot=item.price, quantity=line.quantity,
                                customization=esc(line.customization), notes=esc(line.notes)))
    db.flush(); db.refresh(order); recalc(db, order, r)
    audit(db, r.id, user.email, "items_added", order.order_number); db.commit(); db.refresh(order)
    await hub.broadcast(r.id, {"type": "order_updated", "order": order_dict(order)})
    return {"order": order_dict(order)}

@app.get("/api/menu/items")
def staff_menu_items(db: Session = Depends(get_db), user=Depends(require("admin", "reception"))):
    return {"items": [{"id": i.id, "name": i.name, "price": i.price, "is_available": i.is_available}
                      for i in db.query(models.MenuItem).filter_by(restaurant_id=user.restaurant_id)]}

# ---------- kitchen ----------
@app.get("/api/kitchen/orders")
def kitchen_orders(db: Session = Depends(get_db), user=Depends(require("admin", "kitchen", "reception"))):
    orders = (db.query(models.Order).filter_by(restaurant_id=user.restaurant_id)
              .filter(models.Order.status.in_(["sent_to_kitchen", "preparing", "ready", "completed"]))
              .order_by(models.Order.id.desc()).limit(100).all())
    out = []
    for o in orders:
        d = order_dict(o)
        d["items"] = [i for i in d["items"] if i["kitchen_status"] != "pending"]
        if d["items"]:
            out.append(d)
    return {"orders": out}

@app.patch("/api/kitchen/items/{item_id}/status")
async def kitchen_item_status(item_id: int, body: StatusIn, db: Session = Depends(get_db),
                              user=Depends(require("admin", "kitchen"))):
    if body.status not in ("preparing", "ready"):
        raise HTTPException(400, "Kitchen item status must be preparing or ready.")
    item = (db.query(models.OrderItem).join(models.Order)
            .filter(models.OrderItem.id == item_id, models.Order.restaurant_id == user.restaurant_id).first())
    if not item or item.kitchen_status == "pending":
        raise HTTPException(404, "Kitchen item not found.")
    item.kitchen_status = body.status
    order = item.order
    statuses = [i.kitchen_status for i in order.items if i.kitchen_status != "pending"]
    if statuses and all(s == "ready" for s in statuses) and order.status in ("sent_to_kitchen", "preparing"):
        set_status(db, order, "ready", user.email)
    elif body.status == "preparing" and order.status == "sent_to_kitchen":
        set_status(db, order, "preparing", user.email)
    db.commit(); db.refresh(order)
    await hub.broadcast(user.restaurant_id, {"type": "order_updated", "order": order_dict(order)})
    return {"order": order_dict(order)}

# ---------- admin ----------
@app.get("/api/admin/overview")
def admin_overview(db: Session = Depends(get_db), user=Depends(require("admin"))):
    r = db.get(models.Restaurant, user.restaurant_id)
    return {
        "restaurant": {"name": r.name, "description": r.description, "address": r.address, "phone": r.phone,
                       "logo_url": r.logo_url, "tax_rate": r.tax_rate, "currency": r.currency},
        "categories": [{"id": c.id, "name": c.name, "sort_order": c.sort_order} for c in
                       db.query(models.Category).filter_by(restaurant_id=r.id).order_by(models.Category.sort_order)],
        "items": [{"id": i.id, "category_id": i.category_id, "name": i.name, "description": i.description,
                   "price": i.price, "image_url": i.image_url, "is_veg": i.is_veg,
                   "is_available": i.is_available, "customizations": i.customizations} for i in
                  db.query(models.MenuItem).filter_by(restaurant_id=r.id)],
        "tables": [{"id": t.id, "label": t.label, "is_active": t.is_active,
                    "menu_url": f"{PUBLIC_BASE_URL}/m/{t.qr_token}"} for t in
                   db.query(models.RestaurantTable).filter_by(restaurant_id=r.id)],
        "users": [{"id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": u.is_active} for u in
                  db.query(models.User).filter_by(restaurant_id=r.id)],
    }

@app.put("/api/admin/restaurant")
def update_restaurant(body: RestaurantIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    r = db.get(models.Restaurant, user.restaurant_id)
    for k, v in body.model_dump().items():
        setattr(r, k, esc(v) if isinstance(v, str) else v)
    db.commit(); return {"ok": True}

@app.post("/api/admin/categories")
def create_category(body: CategoryIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    c = models.Category(restaurant_id=user.restaurant_id, name=esc(body.name), sort_order=body.sort_order)
    db.add(c); db.commit(); db.refresh(c); return {"id": c.id, "name": c.name}

@app.put("/api/admin/categories/{cid}")
def update_category(cid: int, body: CategoryIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    c = db.query(models.Category).filter_by(id=cid, restaurant_id=user.restaurant_id).first()
    if not c: raise HTTPException(404, "Category not found.")
    c.name = esc(body.name); c.sort_order = body.sort_order; db.commit(); return {"ok": True}

@app.delete("/api/admin/categories/{cid}")
def delete_category(cid: int, db: Session = Depends(get_db), user=Depends(require("admin"))):
    c = db.query(models.Category).filter_by(id=cid, restaurant_id=user.restaurant_id).first()
    if not c: raise HTTPException(404, "Category not found.")
    if db.query(models.MenuItem).filter_by(category_id=cid).first():
        raise HTTPException(400, "Move or delete this category's items first.")
    db.delete(c); db.commit(); return {"ok": True}

@app.post("/api/admin/items")
def create_item(body: ItemIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    if not db.query(models.Category).filter_by(id=body.category_id, restaurant_id=user.restaurant_id).first():
        raise HTTPException(400, "Invalid category.")
    i = models.MenuItem(restaurant_id=user.restaurant_id, **{**body.model_dump(), "name": esc(body.name)})
    db.add(i); db.commit(); db.refresh(i); return {"id": i.id}

@app.put("/api/admin/items/{iid}")
def update_item(iid: int, body: ItemIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    i = db.query(models.MenuItem).filter_by(id=iid, restaurant_id=user.restaurant_id).first()
    if not i: raise HTTPException(404, "Item not found.")
    for k, v in body.model_dump().items():
        setattr(i, k, esc(v) if isinstance(v, str) else v)
    db.commit(); return {"ok": True}

@app.delete("/api/admin/items/{iid}")
def delete_item(iid: int, db: Session = Depends(get_db), user=Depends(require("admin"))):
    i = db.query(models.MenuItem).filter_by(id=iid, restaurant_id=user.restaurant_id).first()
    if not i: raise HTTPException(404, "Item not found.")
    i.is_available = False  # soft-delete preserves order history integrity
    db.commit(); return {"ok": True, "note": "Item marked unavailable (kept for order history)."}

@app.post("/api/admin/items/{iid}/image")
async def upload_image(iid: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                       user=Depends(require("admin"))):
    i = db.query(models.MenuItem).filter_by(id=iid, restaurant_id=user.restaurant_id).first()
    if not i: raise HTTPException(404, "Item not found.")
    if file.content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(400, "Only JPG, PNG or WebP images are allowed.")
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "Image must be under 5 MB.")
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[file.content_type]
    name = f"item-{iid}-{secrets.token_hex(6)}{ext}"
    (UPLOADS / name).write_bytes(data)
    i.image_url = f"/uploads/{name}"; db.commit()
    return {"image_url": i.image_url}

@app.post("/api/admin/tables")
def create_table(body: TableIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    if db.query(models.RestaurantTable).filter_by(restaurant_id=user.restaurant_id, label=body.label.strip()).first():
        raise HTTPException(409, "A table with this label already exists.")
    t = models.RestaurantTable(restaurant_id=user.restaurant_id, label=esc(body.label), qr_token=new_qr_token())
    db.add(t); db.commit(); db.refresh(t)
    return {"id": t.id, "label": t.label, "menu_url": f"{PUBLIC_BASE_URL}/m/{t.qr_token}"}

@app.patch("/api/admin/tables/{tid}")
def toggle_table(tid: int, body: dict, db: Session = Depends(get_db), user=Depends(require("admin"))):
    t = db.query(models.RestaurantTable).filter_by(id=tid, restaurant_id=user.restaurant_id).first()
    if not t: raise HTTPException(404, "Table not found.")
    if "is_active" in body: t.is_active = bool(body["is_active"])
    if body.get("regenerate_token"): t.qr_token = new_qr_token()
    db.commit(); return {"ok": True, "menu_url": f"{PUBLIC_BASE_URL}/m/{t.qr_token}"}

@app.get("/api/admin/tables/{tid}/qr.png")
def qr_png(tid: int, db: Session = Depends(get_db), user=Depends(require("admin", "reception"))):
    t = db.query(models.RestaurantTable).filter_by(id=tid, restaurant_id=user.restaurant_id).first()
    if not t: raise HTTPException(404, "Table not found.")
    import qrcode
    img = qrcode.make(f"{PUBLIC_BASE_URL}/m/{t.qr_token}")
    buf = io.BytesIO(); img.save(buf, format="PNG"); buf.seek(0)
    return StreamingResponse(buf, media_type="image/png",
                             headers={"Content-Disposition": f'attachment; filename="aarvexa-{t.label}-qr.png"'})

@app.post("/api/admin/users")
def create_user(body: UserIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    if db.query(models.User).filter_by(email=body.email.strip().lower()).first():
        raise HTTPException(409, "A user with this email already exists.")
    u = models.User(restaurant_id=user.restaurant_id, name=esc(body.name), email=body.email.strip().lower(),
                    password_hash=hash_password(body.password), role=body.role)
    db.add(u); db.commit(); db.refresh(u); return {"id": u.id}

@app.patch("/api/admin/users/{uid}")
def toggle_user(uid: int, body: dict, db: Session = Depends(get_db), user=Depends(require("admin"))):
    u = db.query(models.User).filter_by(id=uid, restaurant_id=user.restaurant_id).first()
    if not u: raise HTTPException(404, "User not found.")
    if u.id == user.id and body.get("is_active") is False:
        raise HTTPException(400, "You cannot deactivate your own account.")
    if "is_active" in body: u.is_active = bool(body["is_active"])
    if body.get("role") in ("admin", "reception", "kitchen"): u.role = body["role"]
    db.commit(); return {"ok": True}


# ---------- self-service setup & bulk customization ----------
# Any restaurant/hotel owner can set up and customize everything themselves:
# restaurant profile, owner account, tables (+QR), categories and full menu.
ALLOW_PUBLIC_SIGNUP = os.getenv("ALLOW_PUBLIC_SIGNUP", "true").lower() == "true"

class SetupMenuItem(BaseModel):
    category: str = "Menu"; name: str = Field(min_length=1, max_length=160)
    price: float = Field(ge=0, le=100000); is_veg: bool = True
    description: str = ""; customizations: str = ""
class SetupIn(BaseModel):
    restaurant_name: str = Field(min_length=2, max_length=160)
    description: str = ""; address: str = ""; phone: str = ""
    tax_rate: float = Field(default=5.0, ge=0, le=50)
    owner_name: str = Field(min_length=2, max_length=120)
    owner_email: str; owner_password: str = Field(min_length=8)
    table_labels: list[str] = Field(default_factory=list, max_length=200)
    table_count: int = Field(default=0, ge=0, le=200)
    table_prefix: str = "T"
    menu: list[SetupMenuItem] = Field(default_factory=list, max_length=500)
    menu_text: str = ""  # paste format, one per line: Category | Item | Price | veg

def parse_menu_text(text: str):
    """Parse pasted menu lines: 'Category | Item | Price | veg/non-veg [| description]'"""
    items, errors = [], []
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip().strip("-•").strip()
        if not line or line.lower().startswith(("category", "menu")) and "|" not in line:
            continue
        parts = [x.strip() for x in line.split("|")] if "|" in line else [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            errors.append(f"Line {n}: use 'Category | Item | Price | veg'"); continue
        try:
            price = float(re.sub(r"[^0-9.]", "", parts[2]))
        except ValueError:
            errors.append(f"Line {n}: price samajh nahi aaya / invalid price"); continue
        veg_word = parts[3].lower() if len(parts) > 3 else "veg"
        items.append({"category": parts[0] or "Menu", "name": parts[1], "price": price,
                      "is_veg": not any(w in veg_word for w in ("non", "chicken", "egg", "mutton", "fish")),
                      "description": parts[4] if len(parts) > 4 else "", "customizations": ""})
    return items, errors

def create_menu(db, restaurant_id, menu_items):
    cats = {}
    for idx, mi in enumerate(menu_items):
        cat_name = esc(mi["category"]) or "Menu"
        if cat_name not in cats:
            existing = db.query(models.Category).filter_by(restaurant_id=restaurant_id, name=cat_name).first()
            if existing:
                cats[cat_name] = existing
            else:
                c = models.Category(restaurant_id=restaurant_id, name=cat_name, sort_order=len(cats))
                db.add(c); db.flush(); cats[cat_name] = c
        db.add(models.MenuItem(restaurant_id=restaurant_id, category_id=cats[cat_name].id,
                               name=esc(mi["name"]), description=esc(mi.get("description", "")),
                               price=mi["price"], is_veg=mi.get("is_veg", True),
                               customizations=esc(mi.get("customizations", ""))))
    return len(menu_items)

@app.get("/api/setup/status")
def setup_status():
    return {"public_signup_enabled": ALLOW_PUBLIC_SIGNUP}

@app.post("/api/setup/restaurant")
def setup_restaurant(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Self-service onboarding: a new restaurant/hotel creates its own account,
    tables with QR codes, and full menu — no developer needed."""
    if not ALLOW_PUBLIC_SIGNUP:
        raise HTTPException(403, "New restaurant signup is disabled on this installation. Ask the administrator.")
    rate_limit(f"setup:{request.client.host if request.client else 'x'}", 5, 3600)
    email = body.owner_email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(400, "Please enter a valid email.")
    if db.query(models.User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists. Please log in.")
    labels = [esc(x) for x in body.table_labels if esc(x)]
    if not labels and body.table_count:
        labels = [f"{esc(body.table_prefix) or 'T'}{i}" for i in range(1, body.table_count + 1)]
    if len(set(labels)) != len(labels):
        raise HTTPException(400, "Table labels must be unique.")
    menu_items = [m.model_dump() for m in body.menu]
    if body.menu_text.strip():
        parsed, errors = parse_menu_text(body.menu_text)
        if errors:
            raise HTTPException(400, "Menu me kuch lines galat hain: " + "; ".join(errors[:5]))
        menu_items += parsed
    slug_base = re.sub(r"[^a-z0-9]+", "-", body.restaurant_name.lower()).strip("-") or "restaurant"
    slug, n = slug_base, 2
    while db.query(models.Restaurant).filter_by(slug=slug).first():
        slug = f"{slug_base}-{n}"; n += 1
    r = models.Restaurant(name=esc(body.restaurant_name), slug=slug, description=esc(body.description),
                          address=esc(body.address), phone=esc(body.phone), tax_rate=body.tax_rate)
    db.add(r); db.flush()
    owner = models.User(restaurant_id=r.id, name=esc(body.owner_name), email=email,
                        password_hash=hash_password(body.owner_password), role="admin")
    db.add(owner); db.flush()
    for label in labels:
        db.add(models.RestaurantTable(restaurant_id=r.id, label=label, qr_token=new_qr_token()))
    created_items = create_menu(db, r.id, menu_items)
    jti = secrets.token_urlsafe(24)
    db.add(models.SessionRecord(jti=jti, user_id=owner.id,
                                expires_at=datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL)))
    audit(db, r.id, email, "restaurant_setup", r.name)
    db.commit()
    token = create_token(owner, jti)
    response.set_cookie("aarvexa_session", token, httponly=True, samesite="lax",
                        secure=COOKIE_SECURE, max_age=TOKEN_TTL, path="/")
    tables = db.query(models.RestaurantTable).filter_by(restaurant_id=r.id).all()
    return {"restaurant": {"name": r.name, "slug": r.slug},
            "user": {"name": owner.name, "email": owner.email, "role": "admin"},
            "tables_created": len(tables), "menu_items_created": created_items,
            "tables": [{"label": t.label, "menu_url": f"{PUBLIC_BASE_URL}/m/{t.qr_token}"} for t in tables]}

class BulkTablesIn(BaseModel):
    labels: list[str] = Field(default_factory=list, max_length=200)
    prefix: str = "T"; start: int = Field(default=1, ge=1); count: int = Field(default=0, ge=0, le=200)

@app.post("/api/admin/tables/bulk")
def bulk_tables(body: BulkTablesIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    labels = [esc(x) for x in body.labels if esc(x)]
    if not labels and body.count:
        labels = [f"{esc(body.prefix) or 'T'}{i}" for i in range(body.start, body.start + body.count)]
    if not labels:
        raise HTTPException(400, "Table labels ya count do.")
    created, skipped = [], []
    for label in labels:
        if db.query(models.RestaurantTable).filter_by(restaurant_id=user.restaurant_id, label=label).first():
            skipped.append(label); continue
        t = models.RestaurantTable(restaurant_id=user.restaurant_id, label=label, qr_token=new_qr_token())
        db.add(t); created.append(label)
    db.commit()
    return {"created": created, "skipped_existing": skipped}

class MenuImportIn(BaseModel):
    menu_text: str = Field(min_length=1)
    replace_existing: bool = False

@app.post("/api/admin/menu/import")
def import_menu(body: MenuImportIn, db: Session = Depends(get_db), user=Depends(require("admin"))):
    """Owner pastes the whole menu at once:
    Starters | Paneer Tikka | 249 | veg   (one item per line)"""
    items, errors = parse_menu_text(body.menu_text)
    if errors:
        raise HTTPException(400, "Kuch lines galat hain: " + "; ".join(errors[:5]))
    if not items:
        raise HTTPException(400, "Menu me koi item nahi mila.")
    if body.replace_existing:
        for i in db.query(models.MenuItem).filter_by(restaurant_id=user.restaurant_id).all():
            i.is_available = False  # soft-replace: old orders keep their history
    created = create_menu(db, user.restaurant_id, items)
    audit(db, user.restaurant_id, user.email, "menu_import", f"{created} items")
    db.commit()
    return {"items_created": created, "replaced_existing": body.replace_existing}

@app.delete("/api/admin/tables/{tid}")
def delete_table(tid: int, db: Session = Depends(get_db), user=Depends(require("admin"))):
    t = db.query(models.RestaurantTable).filter_by(id=tid, restaurant_id=user.restaurant_id).first()
    if not t: raise HTTPException(404, "Table not found.")
    if db.query(models.Order).filter_by(table_id=tid).first():
        t.is_active = False; db.commit()
        return {"ok": True, "note": "Table has order history, so it was disabled instead of deleted."}
    db.delete(t); db.commit(); return {"ok": True}

# ---------- websocket ----------
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    token = ws.query_params.get("token", "") or ws.cookies.get("aarvexa_session", "")
    data = decode_token(token) if token else None
    db = SessionLocal()
    try:
        if data:
            sess = db.query(models.SessionRecord).filter_by(jti=data["jti"]).first()
            if not sess or sess.revoked:
                await ws.close(code=4401); return
            restaurant_id, role = data["restaurant_id"], data["role"]
        else:
            # customer channel: table token scopes events to that restaurant
            table_token = ws.query_params.get("table_token", "")
            t = db.query(models.RestaurantTable).filter_by(qr_token=table_token, is_active=True).first()
            if not t:
                await ws.close(code=4401); return
            restaurant_id, role = t.restaurant_id, "customer"
    finally:
        db.close()
    await hub.connect(ws, restaurant_id, role)
    try:
        await ws.send_json({"type": "connected"})
        while True:
            await ws.receive_text()  # ping/keepalive
    except WebSocketDisconnect:
        hub.disconnect(ws)

# ---------- frontend ----------
app.mount("/uploads", StaticFiles(directory=str(UPLOADS)), name="uploads")
app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")

@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    return FileResponse(FRONTEND / "index.html")

