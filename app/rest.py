"""Commerce REST API for the web app. Thin wrappers over core, so every guardrail still applies."""
import json, os, threading, time
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from . import agent, core, features

recent, recent_lock = {}, threading.Lock()

def limit(name, most, seconds, message):
    """Refuses more than `most` uses of `name` in the last `seconds`. Kept in memory, so a restart clears it."""
    now = time.time()
    with recent_lock:
        for key in [k for k, (times, span) in recent.items() if times[-1] < now - span]:
            del recent[key]
        times = [t for t in recent.get(name, ([], 0))[0] if t > now - seconds]
        if len(times) >= most:
            raise ValueError(message)
        recent[name] = (times + [now], seconds)

def route(mcp, path, method, auth=True):
    """Registers fn at path. Parses JSON, checks the Bearer token, turns ValueError into a 400."""
    def wrap(fn):
        async def handler(request):
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            u = core.user_for(token) if auth else None
            if auth and not u:
                return JSONResponse({"error": "unauthorized"}, 401)
            try:
                raw = await request.body()
                body = json.loads(raw) if raw else {}
                if not isinstance(body, dict):
                    raise ValueError("Body must be a JSON object")
                args = {"body": body, "q": request.query_params, **request.path_params}
                # a thread, so a slow AI reply does not freeze other users' requests
                result = await (run_in_threadpool(fn, u, token, **args) if auth else run_in_threadpool(fn, **args))
                return JSONResponse(result)
            except json.JSONDecodeError:
                return JSONResponse({"error": "Body must be JSON"}, 400)
            except (ValueError, TypeError, KeyError) as e:
                return JSONResponse({"error": str(e)}, 400)
        mcp.custom_route(path, methods=[method])(handler)
        return fn
    return wrap

def num(q, key, kind=int):
    return kind(q[key]) if q.get(key) not in (None, "") else None

def filters(q):
    return {"veg_only": q.get("veg_only") == "true", "max_price": num(q, "max_price"), "max_eta": num(q, "max_eta"),
            "min_rating": num(q, "min_rating", float) or 0, "min_spice": num(q, "min_spice") or 0}

def profile(u):
    return {**{k: u[k] for k in ("email", "diet", "city", "allergens", "budget")},
            "uncheckable": core.uncheckable(u["allergens"])}

def full(dishes):
    return [{**x, **core.about(core.DISHES[x["dish_id"]])} for x in dishes]

def register(mcp):
    @route(mcp, "/api/signup", "POST", auth=False)
    def signup(body, q):
        limit("signup", 60, 3600, "Too many new accounts right now. Please try again later")
        token = core.create_user(body, body.get("email", ""), body.get("password", ""))
        return {"token": token}

    @route(mcp, "/api/login", "POST", auth=False)
    def login(body, q):
        limit(f"login {str(body.get('email', '')).strip().lower()[:200]}", 10, 900, "Too many login attempts. Please try again in 15 minutes")
        return {"token": core.login(body.get("email", ""), body.get("password", ""))}

    if os.getenv("ALLOW_TEST_USERS") == "1":  # only on during automated tests
        @route(mcp, "/api/eval/token", "POST", auth=False)
        def eval_token(body, q):
            return {"token": core.create_user(body)}

    @route(mcp, "/api/logout", "POST")
    def logout(u, token, body, q):
        core.logout(token)
        return {"ok": True}

    @route(mcp, "/api/me", "GET")
    def me(u, token, body, q):
        return profile(u)

    @route(mcp, "/api/me/allergens", "POST")
    def allergens(u, token, body, q):
        return profile(core.set_allergens(u, body.get("allergens")))

    @route(mcp, "/api/restaurants", "GET")
    def restaurants(u, token, body, q):
        whole_city = {"top": 100, "each": 50} if q.get("all") == "true" else {}
        found = core.search(u, q.get("query", ""), q.get("cuisine", ""), **filters(q), **whole_city)
        return [{**r, "dishes": full(r["dishes"])} for r in found]

    @route(mcp, "/api/search", "GET")
    def find(u, token, body, q):
        found = core.find(u, q.get("query", "").strip()[:100], **filters(q))
        return {"note": found["note"], **{k: [{**r, "dishes": full(r["dishes"])} for r in found[k]] for k in ("restaurants", "named")}}

    @route(mcp, "/api/restaurants/{rid}/menu", "GET")
    def menu(u, token, body, q, rid):
        return full(core.menu(u, rid))

    @route(mcp, "/api/cart", "GET")
    def cart(u, token, body, q):
        return core.cart(u)

    @route(mcp, "/api/cart", "POST")
    def add(u, token, body, q):
        return core.add_to_cart(u, body["dish_id"], int(body.get("quantity", 1)))

    @route(mcp, "/api/orders/preview", "POST")
    def preview(u, token, body, q):
        return core.preview(u, body.get("max_total"))

    @route(mcp, "/api/orders", "POST")
    def place(u, token, body, q):
        return core.place(u, body["confirmation_id"], body.get("confirmed_above_2000") is True)

    @route(mcp, "/api/orders", "GET")
    def orders(u, token, body, q):
        return core.orders(u)

    @route(mcp, "/api/orders/{oid}", "GET")
    def track(u, token, body, q, oid):
        return core.track(u, oid)

    @route(mcp, "/api/orders/{oid}/cancel", "POST")
    def cancel(u, token, body, q, oid):
        return core.cancel(u, oid)

    @route(mcp, "/api/dishes/{did}", "GET")
    def dish(u, token, body, q, did):
        return core.details(u, did)

    @route(mcp, "/api/dishes/{did}/price", "GET")
    def price(u, token, body, q, did):
        result = features.price_check(u, did)
        return {**result, **{k: full(result[k]) for k in ("better_value", "similar_here")}}

    @route(mcp, "/api/cart/portions", "GET")
    def portions(u, token, body, q):
        return features.portion_check(u, num(q, "people") or 0, q.get("sharing") != "false")

    @route(mcp, "/api/dishes/{did}/why-not", "GET")
    def why_not(u, token, body, q, did):
        return features.why_not(u, did)

    @route(mcp, "/api/chat", "POST")
    def chat(u, token, body, q):
        text = str(body.get("message", "")).strip()
        if not 0 < len(text) <= 1000:
            raise ValueError("Message must be 1 to 1000 characters")
        limit(f"chat {u['id']}", 30, 3600, "You've sent a lot of messages. Please try again in an hour")
        limit("chat", int(os.getenv("CHAT_DAILY_LIMIT", "300")), 86400, "Genie has reached today's limit. You can still order from the menu")
        return agent.chat(u, text)

    @route(mcp, "/api/chat", "GET")
    def history(u, token, body, q):
        return agent.history(u)

    @route(mcp, "/api/chat/reset", "POST")
    def reset(u, token, body, q):
        agent.reset(u)
        return {"ok": True}

    static = Path(__file__).parent / "static"
    page = static / "index.html"
    photos = {i["photo"] for i in core.INFO.values()}

    @mcp.custom_route("/photos/{name}", methods=["GET"])
    async def photo(request):
        name = request.path_params["name"]
        if name == "credits.json" or (name in photos and (static / "photos" / name).exists()):
            return FileResponse(static / "photos" / name, headers={"Cache-Control": "max-age=86400"})
        return JSONResponse({"error": "not found"}, 404)

    @mcp.custom_route("/", methods=["GET"])
    async def home(request):
        return FileResponse(page)
