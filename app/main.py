from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from starlette.responses import JSONResponse
from . import core, features, rest

class Dish(BaseModel):
    dish_id: str; name: str; restaurant: str; veg_type: str; price: int; spice_level: int; rating: float; eta_minutes: int
class Item(Dish):
    quantity: int
class Restaurant(BaseModel):
    restaurant_id: str; name: str; cuisine: str; rating: float; dishes: list[Dish]
class Cart(BaseModel):
    items: list[Item]; total: int
class Preview(Cart):
    confirmation_id: str; needs_extra_confirmation: bool; over_default_budget: bool
class Order(BaseModel):
    order_id: str; total: int; status: str

mcp = FastMCP("twiggy", stateless_http=True,
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

def me(ctx: Context):
    header = ctx.request_context.request.headers.get("authorization", "")
    if u := core.user_for(header.removeprefix("Bearer ")):
        return u
    raise ValueError("Unauthorized")

@mcp.tool()
def search_restaurants(ctx: Context, query: str = "", cuisine: str = "", veg_only: bool = False,
                       max_price: int | None = None, min_rating: float = 0, max_eta: int | None = None,
                       min_spice: int = 0) -> list[Restaurant]:
    """Search open restaurants. query matches a dish or restaurant name. Results are already safe for the user's diet and allergens."""
    return core.search(me(ctx), query, cuisine, veg_only, max_price, min_rating, max_eta, min_spice)

@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> list[Dish]:
    """Menu of one restaurant, filtered to dishes safe for this user."""
    return core.menu(me(ctx), restaurant_id)

@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> Cart:
    """Set a dish's quantity in the cart (0 removes it)."""
    return core.add_to_cart(me(ctx), dish_id, quantity)

@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Show the cart."""
    return core.cart(me(ctx))

@mcp.tool()
def preview_order(ctx: Context, max_total: int | None = None) -> Preview:
    """Preview the order. Pass max_total if the user stated a spending limit. Show the result and wait for an explicit yes."""
    return core.preview(me(ctx), max_total)

@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, confirmed_above_2000: bool = False) -> Order:
    """Place the order ONLY after the user said yes to the preview. Above ₹2000 ask a second time first."""
    return core.place(me(ctx), confirmation_id, confirmed_above_2000)

@mcp.tool()
def track_order(ctx: Context, order_id: str) -> Order:
    """Order status."""
    return core.track(me(ctx), order_id)

@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> Order:
    """Cancel an order that is not yet being prepared."""
    return core.cancel(me(ctx), order_id)

class Swap(Dish):
    restaurant_id: str
class WhyNot(BaseModel):
    dish: str; blocked: bool; reason: str; swaps: list[Swap]
class Person(BaseModel):
    name: str; diet: str; allergens: list[str] = []; budget: int | None = None; craving: str = ""
class Pick(BaseModel):
    person: str; dish_id: str; dish: str; price: int; got_craving: bool; over_budget_by: int
class Plan(BaseModel):
    restaurant_id: str; restaurant: str; picks: list[Pick]; total: int; cravings_met: int; over_budget: int; rating: float

@mcp.tool()
def why_not(ctx: Context, dish_id: str) -> WhyNot:
    """Explain why a dish is blocked for this user and offer the closest safe swaps. dish_id may also be a dish name."""
    return features.why_not(me(ctx), dish_id)

@mcp.tool()
def plan_group_order(ctx: Context, people: list[Person]) -> list[Plan]:
    """Find one restaurant with a safe dish for each person. Suggestion only: it does not add to the cart."""
    return features.group_plan(me(ctx), [p.model_dump() for p in people])

rest.register(mcp)
inner = mcp.streamable_http_app()

async def app(scope, receive, send):  # reject bad tokens with a real 401
    if scope["type"] == "http" and scope["path"].startswith("/mcp"):
        auth = dict(scope["headers"]).get(b"authorization", b"").decode("latin1")
        if not (auth.startswith("Bearer ") and core.user_for(auth[7:])):
            return await JSONResponse({"error": "unauthorized"}, 401)(scope, receive, send)
    await inner(scope, receive, send)
