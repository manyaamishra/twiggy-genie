import os, secrets, httpx
c = httpx.Client(base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000"))
email = f"test{secrets.token_hex(4)}@example.com"
me = {"email": email, "password": "longpassword", "diet": "veg", "allergens": ["dairy"], "city": "Mumbai"}

assert c.post("/api/signup", json=me).status_code == 200
assert c.post("/api/signup", json=me).status_code == 400             # same email twice
assert c.post("/api/login", json={"email": email, "password": "wrongpassword"}).status_code == 400
tok = c.post("/api/login", json={"email": email, "password": "longpassword"}).json()["token"]
h = {"Authorization": f"Bearer {tok}"}
assert c.get("/api/cart").status_code == 401                         # no token
assert c.get("/api/me", headers=h).json()["allergens"] == ["dairy"]

rest = c.get("/api/restaurants", params={"max_price": 250}, headers=h).json()
assert rest and all(d["price"] <= 250 for r in rest for d in r["dishes"])
dish = rest[0]["dishes"][0]["dish_id"]
menu = c.get(f"/api/restaurants/{rest[0]['restaurant_id']}/menu", headers=h).json()
assert any(d["dish_id"] == dish for d in menu)

from app.core import DISHES  # a dairy dish must be refused, whatever the client sends
bad = next(i for i, d in DISHES.items() if "dairy" in d["allergens"] and d["veg_type"] == "veg")
r = c.post("/api/cart", json={"dish_id": bad}, headers=h)
assert r.status_code == 400 and "dairy" in r.json()["error"]
assert c.get(f"/api/dishes/{bad}/why-not", headers=h).json()["blocked"]

assert c.post("/api/cart", json={"dish_id": dish, "quantity": 2}, headers=h).status_code == 200
cid = c.post("/api/orders/preview", json={}, headers=h).json()["confirmation_id"]
order = c.post("/api/orders", json={"confirmation_id": cid}, headers=h).json()
assert order["status"] == "PLACED"
assert c.post("/api/orders", json={"confirmation_id": cid}, headers=h).status_code == 400  # reused
assert c.get("/api/orders", headers=h).json()[0]["order_id"] == order["order_id"]
assert c.post(f"/api/orders/{order['order_id']}/cancel", headers=h).json()["status"] == "CANCELLED"

c.post("/api/logout", headers=h)
assert c.get("/api/me", headers=h).status_code == 401              # token dead after logout
guess = {"email": "guess" + email, "password": "wrongpassword"}  # password guessing is cut off
errors = [c.post("/api/login", json=guess).json()["error"] for _ in range(11)]
assert "Too many" not in errors[9] and "Too many" in errors[10]
print("REST PASSED")
