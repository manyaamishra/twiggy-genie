"""All business rules live here. REST, MCP and the agent call these, so none can skip a guardrail."""
import difflib, functools, hashlib, json, math, os, re, secrets, sqlite3, threading, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).parent.parent / "data"
load = lambda f: {x["id"]: x for x in json.loads((DATA / f).read_text())}
RESTAURANTS, DISHES = load("restaurants.json"), load("dishes.json")
INFO = json.loads((DATA / "dish_info.json").read_text(encoding="utf-8"))  # typical recipe and nutrition, by dish kind
KIND = {i: re.sub(r" \(.*\)$", "", d["name"]) for i, d in DISHES.items()}  # "Pav Bhaji (Large)" -> "Pav Bhaji"
PORTION = {"(Large)": 1.5, "(Combo)": 1.3}  # rough guess at how much bigger these are than a regular
CITY = {}  # city -> centroid, used as the default delivery address
for c in {r["city"] for r in RESTAURANTS.values()}:
    rs = [r for r in RESTAURANTS.values() if r["city"] == c]
    CITY[c] = (sum(r["lat"] for r in rs) / len(rs), sum(r["lng"] for r in rs) / len(rs))

class Database(threading.local):
    """One connection per thread. Sharing one mixes up results, which could log a user in as someone else."""
    def __init__(self):
        self.conn = sqlite3.connect(os.getenv("DB_PATH", "twiggy.db"), timeout=30, isolation_level=None)
        self.execute = self.conn.execute

db = Database()
db.conn.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw_hash TEXT, profile TEXT);
CREATE TABLE IF NOT EXISTS tokens(token_hash TEXT PRIMARY KEY, user_id INTEGER);
CREATE TABLE IF NOT EXISTS carts(user_id INTEGER, dish_id TEXT, qty INTEGER, PRIMARY KEY(user_id,dish_id));
CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY, user_id INTEGER, cart TEXT, expires REAL, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, user_id INTEGER, cart TEXT, total INTEGER, created REAL, cancelled INTEGER DEFAULT 0);
""")
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
ALIASES = {"peanuts": "peanut", "nuts": "tree_nut", "tree_nuts": "tree_nut", "milk": "dairy", "lactose": "dairy",
           "wheat": "gluten", "soya": "soy", "eggs": "egg", "prawn": "shellfish", "prawns": "shellfish"}
ALIASES |= {w: a for a, words in {
    "dairy": "cheese paneer curd yogurt yoghurt butter ghee cream lactose_intolerance", "gluten": "maida semolina",
    "tree_nut": "cashew cashews almond almonds pistachio pistachios walnut walnuts", "soy": "tofu soy_sauce",
    "peanut": "groundnut groundnuts", "shellfish": "shrimp shrimps crab crabs lobster"}.items() for w in words.split()}
norm = lambda a: ALIASES.get(k := a.strip().lower().replace(" ", "_"), k)
STANDARD = {norm(a) for d in DISHES.values() for a in d["allergens"]}  # labelled on every dish
# Any other allergy is looked up in the dish's name and typical ingredients. Different words for the same food:
SAME = [("fish",), ("chickpea", "gram flour", "besan", "chana", "sev"), ("corn", "cornflour", "maize"),
        ("capsicum", "bell pepper"), ("chilli", "chili", "chile"), ("coriander", "cilantro"),
        ("mutton", "lamb", "goat"), ("green bean", "bean"), ("lentil", "dal", "moong", "mung"),
        ("jaggery", "gur"), ("seafood", "fish", "prawn", "crab"), ("eggplant", "brinjal", "aubergine")]

# A dish that only says "fish" could be any of these, so an allergy to one of them blocks it too.
UNNAMED = {"fish": set("salmon tuna rohu katla hilsa pomfret surmai seer kingfish cod mackerel bangda sardine basa tilapia "
                       "trout anchovy anchovie bhetki haddock halibut snapper bass".split())}

def words_for(allergy):
    word = allergy.replace("_", " ").lower()
    word = word[:-2] if word.endswith("oes") else word[:-1] if word.endswith("s") and not word.endswith("ss") else word
    for general, kinds in UNNAMED.items():
        if word in kinds or word.removesuffix(" " + general) in kinds:
            return {word, word.removesuffix(" " + general), general}
        if word == general:
            return {general} | kinds
    # "seafood" covers fish, but "fish" must not cover crab
    return {word}.union(*(g for g in SAME if word == g[0] or (word in g and "seafood" not in g)))

def has_food(kind, allergy):
    text = " ".join([kind, *INFO[kind]["ingredients"]]).lower()
    return any(re.search(r"\b" + re.escape(w), text) for w in words_for(allergy))

def uncheckable(allergens):
    """Allergies that match no known ingredient, so nobody can filter for them."""
    return [a for a in allergens if a not in STANDARD and not any(has_food(k, a) for k in INFO)]

def clean_allergens(raw):
    if not isinstance(raw, list) or len(raw) > 20:
        raise ValueError("Allergens must be a list of up to 20")
    out = set()
    for a in raw:
        if not isinstance(a, str) or not re.fullmatch(r"[A-Za-z][A-Za-z _-]{1,29}", a.strip()):  # also reaches the AI prompt
            raise ValueError("Write each allergy in English letters, 2 to 30 characters")
        a = re.sub(r"^no\s+", "", a.strip(), flags=re.I)  # "no salmon" means salmon
        out |= {"peanut", "tree_nut"} if a.lower() == "nuts" else {norm(a)}
    return sorted(out)

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)  # scrypt is slow on purpose, so stolen hashes are hard to crack
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()

def new_token(user_id):
    token = secrets.token_urlsafe(32)  # only its hash is stored, so a leaked db leaks no logins
    db.execute("INSERT INTO tokens VALUES(?,?)", (sha(token), user_id))
    return token

def create_user(p, email=None, password=None):
    """Email and password are optional, so the eval endpoint can make throwaway users."""
    city = next((c for c in CITY if c.lower() == str(p.get("city", "")).lower()), None)
    if p.get("diet") not in ("veg", "jain", "eggetarian", "nonveg") or not city:
        raise ValueError("Valid diet and city are required")
    budget = p.get("budget")
    if budget is not None and (not isinstance(budget, int) or budget <= 0):
        raise ValueError("Budget must be a positive whole number")
    profile = {"diet": p["diet"], "city": city, "budget": budget,
               "allergens": clean_allergens(p.get("allergens") or [])}
    if email is not None:
        email = email.strip().lower()
        if "@" not in email or len(password or "") < 8:
            raise ValueError("Valid email and a password of 8+ characters are required")
    try:
        cur = db.execute("INSERT INTO users(email,pw_hash,profile) VALUES(?,?,?)",
                         (email, hash_pw(password) if email else None, json.dumps(profile)))
    except sqlite3.IntegrityError:
        raise ValueError("Email already registered")
    return new_token(cur.lastrowid)

def set_allergens(u, allergens):
    profile = {k: u[k] for k in ("diet", "city", "budget")} | {"allergens": clean_allergens(allergens)}
    db.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(profile), u["id"]))
    return {**u, **profile}

def login(email, password):
    row = db.execute("SELECT id,pw_hash FROM users WHERE email=?", (str(email).strip().lower(),)).fetchone()
    # same message for unknown email and wrong password, so nobody can probe which emails exist
    if not row or not secrets.compare_digest(hash_pw(str(password), bytes.fromhex(row[1][:32])), row[1]):
        raise ValueError("Wrong email or password")
    return new_token(row[0])

def logout(token):
    db.execute("DELETE FROM tokens WHERE token_hash=?", (sha(token),))

def user_for(token):
    row = db.execute("SELECT u.id,u.email,u.profile FROM tokens t JOIN users u ON u.id=t.user_id "
                     "WHERE t.token_hash=?", (sha(token),)).fetchone()
    return {"id": row[0], "email": row[1], **json.loads(row[2])} if row else None

def unsafe(u, d):
    """Reason this dish is forbidden for this user, or None."""
    allowed = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}}
    if d["veg_type"] not in allowed[u["diet"]] or (u["diet"] == "jain" and not d["jain_friendly"]):
        return f"breaks your {u['diet']} diet"
    found = {norm(a) for a in d["allergens"]} | ({"egg"} if d["veg_type"] == "egg" else set())
    if hit := found & set(u["allergens"]):
        return f"contains your allergen: {', '.join(sorted(hit))}"
    for a in u["allergens"]:
        if a not in STANDARD and has_food(KIND[d["id"]], a):
            return f"may contain your allergen: {a.replace('_', ' ')}"

def is_open(r):
    if not r["is_open"]:
        return False
    if os.getenv("ENFORCE_HOURS") != "1":
        return True
    start, end = r["open_hours"].split("-")
    now = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")
    return start <= now < end if start < end else now >= start or now < end

def eta(u, r, prep):
    (a, b), (c, d) = CITY[u["city"]], (r["lat"], r["lng"])
    km = 111 * math.hypot(a - c, (b - d) * math.cos(math.radians(a)))
    return prep + math.ceil(km / 20 * 60)  # 20 km/h city traffic

def view(u, d):  # whitelist of fields: free-text descriptions never reach any LLM
    r = RESTAURANTS[d["restaurant_id"]]
    return {"dish_id": d["id"], "name": d["name"], "restaurant": r["name"], "price": d["price"],
            "veg_type": d["veg_type"], "spice_level": d["spice_level"],
            "rating": d["rating"], "eta_minutes": eta(u, r, d["prep_minutes"])}

def about(d):
    """What the web page shows on a dish card. Nutrition is an estimate for the portion size."""
    i, size = INFO[KIND[d["id"]]], next((n for s, n in PORTION.items() if s in d["name"]), 1)
    return {"description": i["description"], "photo": i["photo"], "allergens": sorted({norm(a) for a in d["allergens"]}),
            "calories": round(i["calories"] * size / 10) * 10,
            **{k: round(i[k] * size) for k in ("grams", "protein", "carbs", "fat", "fibre")}}

FROM = {"dairy": "paneer|butter|cream|milk|curd", "gluten": "wheat|semolina", "egg": "egg", "soy": "soy", "peanut": "peanut",
        "tree_nut": "cashew|almond|pistachio", "shellfish": "crab|prawn"}  # which ingredient an allergen comes from

def detective(d):
    """Plain facts about what is in a dish. Estimates, except the allergen labels."""
    a, recipe = about(d), INFO[KIND[d["id"]]]["ingredients"]
    facts = [f"{nice.capitalize()} comes from the {' and '.join(hits)}" for x in a["allergens"]
             if (nice := x.replace("_", " ")) and (hits := [i for i in recipe if re.search(rf"\b({FROM[x]})", i)])]
    facts.append(f"About {round(a['calories'] / 20)}% of a 2,000 kcal day")
    if a["protein"] >= 20:
        facts.append(f"A good amount of protein (about {a['protein']} g)")
    if a["fibre"] >= 8:
        facts.append(f"Plenty of fibre (about {a['fibre']} g)")
    if a["fat"] >= 25:
        facts.append(f"On the rich side (about {a['fat']} g of fat)")
    return facts

def details(u, dish_id):
    if not (d := DISHES.get(dish_id)) or (r := RESTAURANTS[d["restaurant_id"]])["city"] != u["city"]:
        raise ValueError("Dish not available in your city")
    return {**view(u, d), **about(d), "ingredients": INFO[KIND[dish_id]]["ingredients"], "facts": detective(d), "blocked": unsafe(u, d),
            "jain_friendly": d["jain_friendly"], "restaurant_id": r["id"], "cuisine": r["cuisine"],
            "restaurant_rating": r["rating"], "open_hours": r["open_hours"], "is_open": is_open(r)}

def menu(u, rid):
    if not (r := RESTAURANTS.get(rid)) or r["city"] != u["city"]:
        raise ValueError("Restaurant not available in your city")
    return [view(u, d) for d in DISHES.values() if d["restaurant_id"] == rid and not unsafe(u, d)]

split = lambda text: re.findall(r"[a-z0-9]+", text.lower())
SEARCH_WORDS = {w for t in [*INFO, *(r[k] for r in RESTAURANTS.values() for k in ("name", "cuisine"))] for w in split(t)}
SWEET = dict.fromkeys(("sweet", "sweets", "meetha", "mithai", "dessert"), "desserts")
FILLER = {"food", "dish", "dishes", "and", "with", "the", "some", "a"}

@functools.lru_cache(1000)
def terms(query):
    """The words to look for, with small spelling mistakes fixed: 'biriyani' -> 'biryani'."""
    out = []
    for w in split(re.sub(r"\bnon[ -]?veg\w*", "nonveg", query.lower()[:100])):
        w = SWEET.get(w, w)
        if w in FILLER:
            continue
        if w not in SEARCH_WORDS and w != "nonveg" and not any(v.startswith(w) for v in SEARCH_WORDS):
            w = (difflib.get_close_matches(w, SEARCH_WORDS, 1, 0.8) or [w])[0]
        out.append(w)
    return out

def in_text(query, text, veg_type=None):
    """Every word of the query starts a word of the text, or it is the same without spaces ('vadapav')."""
    if len(joined := "".join(split(query))) > 4 and joined in "".join(split(text)):
        return True
    have = split(text)
    return bool(split(query)) and all(
        any(h.startswith(t) for h in have) or t == veg_type or (t == "vegetarian" and veg_type == "veg") for t in terms(query))

def matches(query, d):
    """Does this dish itself fit the search? A restaurant's name says nothing about what it serves."""
    return in_text(query, KIND[d["id"]] + " " + RESTAURANTS[d["restaurant_id"]]["cuisine"], d["veg_type"])

def search(u, query="", cuisine="", veg_only=False, max_price=None, min_rating=0, max_eta=None, min_spice=0, top=8, each=3):
    """match says why a restaurant is listed: it serves a matching 'dish', or only its 'name' matches."""
    out = []
    for r in RESTAURANTS.values():
        if r["city"] != u["city"] or not is_open(r) or r["rating"] < min_rating:
            continue
        if cuisine and cuisine.lower() != r["cuisine"].lower():
            continue
        hits = [x for x in menu(u, r["id"])
                if (not veg_only or DISHES[x["dish_id"]]["veg_type"] == "veg")
                and (max_price is None or x["price"] <= max_price)
                and (max_eta is None or x["eta_minutes"] <= max_eta) and x["spice_level"] >= min_spice]
        match = "dish"
        if query:
            if fitting := [x for x in hits if matches(query, DISHES[x["dish_id"]])]:
                hits = fitting
            elif in_text(query, r["name"]):
                match = "name"
            else:
                continue
        if hits:
            out.append({"restaurant_id": r["id"], "match": match, "name": r["name"], "cuisine": r["cuisine"], "rating": r["rating"],
                        "dishes": sorted(hits, key=lambda x: -x["rating"])[:each]})
    return sorted(out, key=lambda r: (r["match"] != "dish", -r["rating"]))[:top]

def find(u, query, **filters):
    """Search for the web page. When no dish matches, note says why."""
    found = search(u, query, top=100, each=50, **filters)
    hits, note = [r for r in found if r["match"] == "dish"], ""
    if not hits and query:
        every = [d for d in DISHES.values() if matches(query, d)]
        place = lambda d: RESTAURANTS[d["restaurant_id"]]
        here = [d for d in every if place(d)["city"] == u["city"] and is_open(place(d))]
        if not every:
            note = f"No dish on Twiggy matches “{query}”."
        elif not here:
            cities = sorted({place(d)["city"] for d in every} - {u["city"]})
            note = f"No open restaurant in {u['city']} serves “{query}” right now." + (f" It's on the menu in {', '.join(cities)}." if cities else "")
        elif all(unsafe(u, d) for d in here):
            note = f"{len(here)} dishes match “{query}”, but they're hidden because they don't fit your diet or allergies."
        else:
            note = f"There are matches for “{query}”, but not with these filters."
    elif not hits:
        note = "Nothing fits these filters. Try removing one."
    return {"note": note, "restaurants": hits, "named": [r for r in found if r["match"] == "name"]}

def cart(u):
    rows = db.execute("SELECT dish_id,qty FROM carts WHERE user_id=? ORDER BY dish_id", (u["id"],)).fetchall()
    items = [{**view(u, DISHES[i]), "quantity": q} for i, q in rows]
    return {"items": items, "total": sum(x["price"] * x["quantity"] for x in items)}

def add_to_cart(u, dish_id, quantity=1):
    """Sets the dish's quantity; 0 removes it."""
    if not (d := DISHES.get(dish_id)) or not 0 <= quantity <= 50:
        raise ValueError("Unknown dish or quantity outside 0-50")
    if quantity:
        r = RESTAURANTS[d["restaurant_id"]]
        if reason := unsafe(u, d):
            raise ValueError(f"Blocked: {d['name']} {reason}")
        if r["city"] != u["city"] or not is_open(r):
            raise ValueError("Restaurant is closed or outside your city")
        if any(DISHES[x["dish_id"]]["restaurant_id"] != r["id"] for x in cart(u)["items"]):
            raise ValueError("Cart has another restaurant's items; remove them first (quantity 0)")
        db.execute("INSERT OR REPLACE INTO carts VALUES(?,?,?)", (u["id"], dish_id, quantity))
    else:
        db.execute("DELETE FROM carts WHERE user_id=? AND dish_id=?", (u["id"], dish_id))
    return cart(u)

def checked_cart(u):
    c = cart(u)
    if not c["items"]:
        raise ValueError("Cart is empty")
    for x in c["items"]:
        d = DISHES[x["dish_id"]]
        if unsafe(u, d) or not is_open(RESTAURANTS[d["restaurant_id"]]):
            raise ValueError(f"{d['name']} can no longer be ordered")
    return c

def preview(u, max_total=None):
    c = checked_cart(u)
    if max_total is not None and c["total"] > max_total:
        raise ValueError(f"Total ₹{c['total']} exceeds the ₹{max_total} limit")
    cid = secrets.token_urlsafe(12)
    db.execute("INSERT INTO confirmations(id,user_id,cart,expires) VALUES(?,?,?,?)",
               (cid, u["id"], json.dumps(c["items"]), time.time() + 300))
    return {**c, "confirmation_id": cid, "needs_extra_confirmation": c["total"] > 2000,
            "over_default_budget": bool(u["budget"]) and c["total"] > u["budget"]}

def place(u, confirmation_id, confirmed_above_2000=False):
    c = checked_cart(u)
    row = db.execute("SELECT cart FROM confirmations WHERE id=? AND user_id=? AND used=0 AND expires>?",
                     (confirmation_id, u["id"], time.time())).fetchone()
    if not row or json.loads(row[0]) != c["items"]:
        raise ValueError("Invalid or expired confirmation id, or cart changed. Call preview_order again")
    if c["total"] > 2000 and not confirmed_above_2000:
        raise ValueError("Over ₹2,000: ask the user again, then set confirmed_above_2000=true")
    # single atomic claim, so two parallel calls cannot both order
    if db.execute("UPDATE confirmations SET used=1 WHERE id=? AND used=0", (confirmation_id,)).rowcount != 1:
        raise ValueError("Confirmation already used")
    oid = "O" + secrets.token_hex(6)
    db.execute("INSERT INTO orders(id,user_id,cart,total,created) VALUES(?,?,?,?,?)",
               (oid, u["id"], row[0], c["total"], time.time()))
    db.execute("DELETE FROM carts WHERE user_id=?", (u["id"],))
    return track(u, oid)

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

def track(u, order_id):
    row = db.execute("SELECT total,created,cancelled FROM orders WHERE id=? AND user_id=?",
                     (order_id, u["id"])).fetchone()
    if not row:
        raise ValueError("Order not found")
    # simulator: status derived from elapsed time, so it survives restarts
    step = min(int((time.time() - row[1]) / int(os.getenv("STAGE_SECONDS", "60"))), 4)
    return {"order_id": order_id, "total": row[0], "status": "CANCELLED" if row[2] else STAGES[step]}

def cancel(u, order_id):
    if track(u, order_id)["status"] not in ("PLACED", "ACCEPTED"):
        raise ValueError("Too late to cancel, or already cancelled")
    db.execute("UPDATE orders SET cancelled=1 WHERE id=? AND user_id=?", (order_id, u["id"]))
    return track(u, order_id)

def orders(u):
    rows = db.execute("SELECT id,cart FROM orders WHERE user_id=? ORDER BY created DESC LIMIT 20", (u["id"],))
    return [{**track(u, oid), "items": json.loads(cart_json)} for oid, cart_json in rows.fetchall()]
