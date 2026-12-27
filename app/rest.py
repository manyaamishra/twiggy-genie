"""Commerce REST API for the web app. Thin wrappers over core, so every guardrail still applies."""
import json, os
from pathlib import Path
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from . import agent, core, features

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

def register(mcp):
    @route(mcp, "/api/signup", "POST", auth=False)
    def signup(body, q):
        token = core.create_user(body, body.get("email", ""), body.get("password", ""))
        return {"token": token}

    @route(mcp, "/api/login", "POST", auth=False)
    def login(body, q):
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
        return {k: u[k] for k in ("email", "diet", "city", "allergens", "budget")}

    @route(mcp, "/api/restaurants", "GET")
    def restaurants(u, token, body, q):
        return core.search(u, q.get("query", ""), q.get("cuisine", ""), q.get("veg_only") == "true",
                           num(q, "max_price"), num(q, "min_rating", float) or 0, num(q, "max_eta"),
                           num(q, "min_spice") or 0)

    @route(mcp, "/api/restaurants/{rid}/menu", "GET")
    def menu(u, token, body, q, rid):
        return core.menu(u, rid)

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

    @route(mcp, "/api/dishes/{did}/why-not", "GET")
    def why_not(u, token, body, q, did):
        return features.why_not(u, did)

    @route(mcp, "/api/chat", "POST")
    def chat(u, token, body, q):
        text = str(body.get("message", "")).strip()
        if not 0 < len(text) <= 1000:
            raise ValueError("Message must be 1 to 1000 characters")
        return agent.chat(u, text)

    @route(mcp, "/api/chat", "GET")
    def history(u, token, body, q):
        return agent.history(u)

    @route(mcp, "/api/chat/reset", "POST")
    def reset(u, token, body, q):
        agent.reset(u)
        return {"ok": True}

    page = Path(__file__).parent / "static" / "index.html"

    @mcp.custom_route("/", methods=["GET"])
    async def home(request):
        return FileResponse(page)
