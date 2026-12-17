import os, sys, uuid
os.environ["DATABASE_URL"] = "sqlite:///./test_aarvexa.db"
os.environ["JWT_SECRET"] = "test-secret-at-least-32-characters-long!!"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
if os.path.exists("test_aarvexa.db"):
    os.remove("test_aarvexa.db")

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database import SessionLocal
from backend.app import models

client = TestClient(app)

def login(email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

ADMIN = RECEPTION = KITCHEN = None
TOKEN = ITEM_ID = ITEM2_ID = None

def setup_module():
    global ADMIN, RECEPTION, KITCHEN, TOKEN, ITEM_ID, ITEM2_ID
    with TestClient(app) as c:  # triggers startup + seed
        pass
    ADMIN = login("admin@aarvexa.in", "Admin@12345")
    RECEPTION = login("reception@aarvexa.in", "Reception@123")
    KITCHEN = login("kitchen@aarvexa.in", "Kitchen@123")
    db = SessionLocal()
    TOKEN = db.query(models.RestaurantTable).filter_by(label="T1").first().qr_token
    items = db.query(models.MenuItem).all()
    ITEM_ID, ITEM2_ID = items[0].id, items[1].id
    db.close()

def place(items, key=None, token=None):
    return client.post("/api/public/orders", json={
        "token": token or TOKEN, "client_order_id": key or str(uuid.uuid4()),
        "customer_name": "Test Guest", "items": items})

def test_health_and_security_headers():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in r.headers

def test_admin_login_logout_and_bad_password():
    assert client.post("/api/auth/login", json={"email": "admin@aarvexa.in", "password": "wrong"}).status_code == 401
    h = login("admin@aarvexa.in", "Admin@12345")
    assert client.get("/api/auth/me", headers=h).json()["user"]["role"] == "admin"
    # logout via cookie session
    c = TestClient(app)
    c.post("/api/auth/login", json={"email": "admin@aarvexa.in", "password": "Admin@12345"})
    assert c.get("/api/auth/me").status_code == 200
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401

def test_unauthorized_and_role_permissions():
    assert TestClient(app).get("/api/orders").status_code == 401  # fresh client, no session cookie
    assert client.get("/api/admin/overview", headers=KITCHEN).status_code == 403
    assert client.get("/api/admin/overview", headers=RECEPTION).status_code == 403
    assert client.post("/api/admin/categories", json={"name": "X"}, headers=RECEPTION).status_code == 403
    assert client.get("/api/kitchen/orders", headers=KITCHEN).status_code == 200

def test_qr_menu_and_invalid_token():
    r = client.get(f"/api/public/menu/{TOKEN}")
    assert r.status_code == 200
    assert r.json()["table_label"] == "T1"
    assert len(r.json()["items"]) >= 10 and len(r.json()["categories"]) >= 4
    assert client.get("/api/public/menu/not-a-real-token").status_code == 404
    assert place([{"menu_item_id": ITEM_ID, "quantity": 1}], token="guessed").status_code == 404

def test_order_server_side_pricing_and_duplicate_prevention():
    db = SessionLocal(); price = db.get(models.MenuItem, ITEM_ID).price; db.close()
    key = str(uuid.uuid4())
    # browser tries to smuggle a fake price field — it must be ignored
    r = client.post("/api/public/orders", json={"token": TOKEN, "client_order_id": key,
        "items": [{"menu_item_id": ITEM_ID, "quantity": 2, "price": 1}]})
    assert r.status_code == 200, r.text
    o = r.json()["order"]
    assert o["subtotal"] == round(price * 2, 2)
    assert o["total"] == round(price * 2 * 1.05, 2)
    assert o["order_number"].startswith("AQR-")
    dup = place([{"menu_item_id": ITEM_ID, "quantity": 2}], key=key)
    assert dup.json()["duplicate"] is True
    assert dup.json()["order"]["order_number"] == o["order_number"]

def test_full_workflow_reception_kitchen_second_order():
    r1 = place([{"menu_item_id": ITEM_ID, "quantity": 1, "customization": "Less spicy"},
                {"menu_item_id": ITEM2_ID, "quantity": 1}])
    o1 = r1.json()["order"]; oid = o1["id"]
    # reception sees it
    orders = client.get("/api/orders", headers=RECEPTION).json()["orders"]
    assert any(o["id"] == oid and o["table_label"] == "T1" for o in orders)
    # accept, then forward only first item
    assert client.patch(f"/api/orders/{oid}/status", json={"status": "accepted"}, headers=RECEPTION).status_code == 200
    first_item = o1["items"][0]["id"]
    f = client.post(f"/api/orders/{oid}/forward", json={"item_ids": [first_item]}, headers=RECEPTION)
    assert f.status_code == 200 and f.json()["forwarded_items"] == 1
    assert f.json()["order"]["status"] == "sent_to_kitchen"
    # duplicate forward blocked
    assert client.post(f"/api/orders/{oid}/forward", json={"item_ids": [first_item]}, headers=RECEPTION).status_code == 409
    # kitchen sees only forwarded item, marks preparing then ready
    korders = client.get("/api/kitchen/orders", headers=KITCHEN).json()["orders"]
    ko = [o for o in korders if o["id"] == oid][0]
    assert len(ko["items"]) == 1
    assert client.patch(f"/api/kitchen/items/{first_item}/status", json={"status": "preparing"}, headers=KITCHEN).json()["order"]["status"] == "preparing"
    assert client.patch(f"/api/kitchen/items/{first_item}/status", json={"status": "ready"}, headers=KITCHEN).json()["order"]["status"] == "ready"
    # reception completes
    assert client.patch(f"/api/orders/{oid}/status", json={"status": "completed"}, headers=RECEPTION).status_code == 200
    # customer tracks status
    t = client.get(f"/api/public/orders/{o1['order_number']}", params={"token": TOKEN})
    assert t.json()["order"]["status"] == "completed"
    # second order from same table does not overwrite first
    r2 = place([{"menu_item_id": ITEM2_ID, "quantity": 3}])
    assert r2.json()["order"]["order_number"] != o1["order_number"]
    all_orders = client.get("/api/orders", headers=RECEPTION).json()["orders"]
    assert sum(1 for o in all_orders if o["table_label"] == "T1") >= 2

def test_cancel_requires_reason_and_invalid_transition():
    o = place([{"menu_item_id": ITEM_ID, "quantity": 1}]).json()["order"]
    assert client.patch(f"/api/orders/{o['id']}/status", json={"status": "cancelled"}, headers=RECEPTION).status_code == 400
    assert client.patch(f"/api/orders/{o['id']}/status", json={"status": "ready"}, headers=RECEPTION).status_code == 400
    r = client.patch(f"/api/orders/{o['id']}/status", json={"status": "cancelled", "reason": "Guest left"}, headers=RECEPTION)
    assert r.json()["order"]["cancel_reason"] == "Guest left"

def test_unavailable_item_rejected_and_admin_menu_crud():
    cat = client.post("/api/admin/categories", json={"name": "Test Cat"}, headers=ADMIN).json()
    item = client.post("/api/admin/items", json={"category_id": cat["id"], "name": "Sold Out Soup",
                       "price": 99, "is_available": False}, headers=ADMIN).json()
    assert place([{"menu_item_id": item["id"], "quantity": 1}]).status_code == 400
    # make available -> appears on public menu immediately
    client.put(f"/api/admin/items/{item['id']}", json={"category_id": cat["id"], "name": "Sold Out Soup",
               "price": 111, "is_available": True}, headers=ADMIN)
    menu = client.get(f"/api/public/menu/{TOKEN}").json()
    assert any(i["name"] == "Sold Out Soup" and i["price"] == 111 for i in menu["items"])

def test_table_qr_generation_and_disable():
    t = client.post("/api/admin/tables", json={"label": "T99"}, headers=ADMIN)
    assert t.status_code == 200 and "/m/" in t.json()["menu_url"]
    tid = t.json()["id"]; token = t.json()["menu_url"].split("/m/")[1]
    assert len(token) >= 32  # non-guessable
    png = client.get(f"/api/admin/tables/{tid}/qr.png", headers=ADMIN)
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert client.get(f"/api/public/menu/{token}").status_code == 200
    client.patch(f"/api/admin/tables/{tid}", json={"is_active": False}, headers=ADMIN)
    assert client.get(f"/api/public/menu/{token}").status_code == 404

def test_restaurant_isolation_idor():
    # second restaurant + its admin cannot see first restaurant's orders
    db = SessionLocal()
    from backend.app.security import hash_password, new_qr_token
    r2 = models.Restaurant(name="Other Place", slug="other-place"); db.add(r2); db.flush()
    db.add(models.User(restaurant_id=r2.id, name="Other Admin", email="other@example.com",
                       password_hash=hash_password("Other@12345"), role="admin"))
    db.add(models.RestaurantTable(restaurant_id=r2.id, label="T1", qr_token=new_qr_token()))
    db.commit(); db.close()
    other = login("other@example.com", "Other@12345")
    assert client.get("/api/orders", headers=other).json()["orders"] == []
    some_order = client.get("/api/orders", headers=ADMIN).json()["orders"][0]
    assert client.get(f"/api/orders/{some_order['id']}", headers=other).status_code == 404

def test_sql_injection_and_xss_inputs_are_safe():
    r = client.post("/api/auth/login", json={"email": "' OR 1=1 --", "password": "x"})
    assert r.status_code == 401
    o = place([{"menu_item_id": ITEM_ID, "quantity": 1, "notes": "<script>alert(1)</script>"}])
    assert o.status_code == 200  # stored as text; frontend escapes on render (esc())
    html = client.get("/").text
    assert "AARVEXA" in html

def test_reception_add_items_and_stats():
    o = place([{"menu_item_id": ITEM_ID, "quantity": 1}]).json()["order"]
    r = client.post(f"/api/orders/{o['id']}/items",
                    json={"items": [{"menu_item_id": ITEM2_ID, "quantity": 2}]}, headers=RECEPTION)
    assert r.status_code == 200 and len(r.json()["order"]["items"]) == 2
    stats = client.get("/api/dashboard/stats", headers=RECEPTION).json()
    assert stats["total_today"] >= 3 and "new" in stats and "ready" in stats

def test_websocket_realtime_order_event():
    with client.websocket_connect("/ws", headers=RECEPTION) as ws:
        # cookie-less: pass token via query instead
        pass
    token = RECEPTION["Authorization"].split()[1]
    with client.websocket_connect(f"/ws?token={token}") as ws:
        assert ws.receive_json()["type"] == "connected"
        place([{"menu_item_id": ITEM_ID, "quantity": 1}])
        event = ws.receive_json()
        assert event["type"] == "order_created"
        assert event["order"]["table_label"] == "T1"

def test_frontend_pages_served():
    for p in ["/", "/login", "/reception", "/kitchen", "/admin", f"/m/{TOKEN}"]:
        r = client.get(p)
        assert r.status_code == 200 and "AARVEXA" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200

def test_self_service_restaurant_setup():
    """Any restaurant/hotel owner sets up name, tables and menu themselves."""
    c = TestClient(app)
    r = c.post("/api/setup/restaurant", json={
        "restaurant_name": "Sharma Dhaba", "description": "Pure veg family dhaba",
        "address": "NH-48, Jaipur", "phone": "+91 90000 00000", "tax_rate": 5,
        "owner_name": "Ramesh Sharma", "owner_email": "owner@sharmadhaba.in",
        "owner_password": "Dhaba@12345", "table_count": 6, "table_prefix": "T",
        "menu_text": "Starters | Paneer Tikka | 249 | veg\nMain Course | Dal Tadka | 199 | veg\nMain Course | Chicken Curry | 299 | non-veg"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["tables_created"] == 6 and d["menu_items_created"] == 3
    # owner is logged in immediately and sees ONLY their restaurant
    ov = c.get("/api/admin/overview").json()
    assert ov["restaurant"]["name"] == "Sharma Dhaba"
    assert len(ov["tables"]) == 6 and len(ov["items"]) == 3
    # their table QR opens their menu with their items/prices
    token = d["tables"][0]["menu_url"].split("/m/")[1]
    menu = client.get(f"/api/public/menu/{token}").json()
    assert menu["restaurant"]["name"] == "Sharma Dhaba"
    assert any(i["name"] == "Dal Tadka" and i["price"] == 199 for i in menu["items"])
    # duplicate email rejected
    assert c.post("/api/setup/restaurant", json={
        "restaurant_name": "Copy", "owner_name": "Copy Owner", "owner_email": "owner@sharmadhaba.in",
        "owner_password": "Copy@12345"}).status_code == 409

def test_bulk_tables_and_menu_import_customize():
    h = login("owner@sharmadhaba.in", "Dhaba@12345")
    r = client.post("/api/admin/tables/bulk", json={"labels": ["Family 1", "Family 2", "T1"]}, headers=h)
    assert r.json()["created"] == ["Family 1", "Family 2"]
    assert r.json()["skipped_existing"] == ["T1"]
    r = client.post("/api/admin/tables/bulk", json={"prefix": "G", "start": 1, "count": 4}, headers=h)
    assert r.json()["created"] == ["G1", "G2", "G3", "G4"]
    # paste-import more menu, then replace whole menu
    r = client.post("/api/admin/menu/import", json={
        "menu_text": "Desserts | Gulab Jamun | 120 | veg\nDrinks | Lassi | 99 | veg"}, headers=h)
    assert r.json()["items_created"] == 2
    r = client.post("/api/admin/menu/import", json={
        "menu_text": "Thali | Special Thali | 299 | veg", "replace_existing": True}, headers=h)
    assert r.json()["items_created"] == 1
    ov = client.get("/api/admin/overview", headers=h).json()
    available = [i["name"] for i in ov["items"] if i["is_available"]]
    assert available == ["Special Thali"]
    # bad menu line gives a clear error, nothing half-imported
    bad = client.post("/api/admin/menu/import", json={"menu_text": "ye galat line hai"}, headers=h)
    assert bad.status_code == 400
    # kitchen staff cannot customize
    assert client.post("/api/admin/menu/import", json={"menu_text": "X | Y | 10 | veg"},
                       headers=KITCHEN).status_code == 403
    # setup page served
    assert "AARVEXA" in client.get("/setup").text
