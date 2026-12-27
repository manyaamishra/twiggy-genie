"""Why-not swaps and group planning. Safety comes from core.unsafe, so it is never relaxed."""
import math
from statistics import median
from . import core

def find_dish(u, name):
    """A dish id, or a name looked up in the user's city. Blocked dishes count too: that is the point."""
    if name in core.DISHES:
        return core.DISHES[name]
    q = name.strip().lower()
    local = [d for d in core.DISHES.values() if core.RESTAURANTS[d["restaurant_id"]]["city"] == u["city"]]
    hits = [d for d in local if d["name"].lower() == q] or [d for d in local if core.matches(q, d)]
    if not hits:
        raise ValueError(f"No restaurant in {u['city']} has a dish called '{name}'. It is missing from the menus, "
                         "not blocked by the user's diet. Restaurant names do not show what they serve")
    return min(hits, key=lambda d: (not core.unsafe(u, d), len(d["name"])))  # prefer the blocked one asked about

def why_not(u, dish_id):
    d = find_dish(u, dish_id)
    home = core.RESTAURANTS[d["restaurant_id"]]
    reason = core.unsafe(u, d)
    if not reason and (home["city"] != u["city"] or not core.is_open(home)):
        reason = "is from a restaurant that is closed or outside your city"
    words = set(d["name"].lower().split())

    def closeness(x):
        o = core.DISHES[x["dish_id"]]
        return (2 * len(words & set(o["name"].lower().split())) + (o["restaurant_id"] == home["id"])
                - abs(o["price"] - d["price"]) / 100 - abs(o["spice_level"] - d["spice_level"]))

    swaps = []
    if reason:
        for r in core.RESTAURANTS.values():
            if r["city"] == u["city"] and core.is_open(r):
                swaps += [{**x, "restaurant_id": r["id"], "restaurant": r["name"]} for x in core.menu(u, r["id"])]
    return {"dish": d["name"], "blocked": bool(reason), "reason": reason or "You can order this",
            "swaps": sorted(swaps, key=closeness, reverse=True)[:3]}

def group_plan(u, people):
    """people: [{name, diet, allergens, budget, craving}]. Finds restaurants that can feed everyone."""
    if not 2 <= len(people) <= 8:
        raise ValueError("Group needs 2 to 8 people")
    for p in people:
        if p["diet"] not in ("veg", "jain", "eggetarian", "nonveg"):
            raise ValueError(f"Invalid diet for {p['name']}")
    plans = []
    for r in core.RESTAURANTS.values():
        if r["city"] != u["city"] or not core.is_open(r):
            continue
        dishes = [d for d in core.DISHES.values() if d["restaurant_id"] == r["id"]]
        picks, matched, over = [], 0, 0
        for p in people:
            me = {"diet": p["diet"], "allergens": [core.norm(a) for a in p["allergens"]]}
            safe = [d for d in dishes if not core.unsafe(me, d)]
            if not safe:
                break
            craving = p["craving"].lower().split()
            likes = lambda d: any(w in d["name"].lower() for w in craving)
            extra = lambda d: max(0, d["price"] - p["budget"]) if p["budget"] else 0
            best = min(safe, key=lambda d: (not likes(d), extra(d), -d["rating"]))
            matched += likes(best)
            over += extra(best)
            picks.append({"person": p["name"], "dish_id": best["id"], "dish": best["name"], "price": best["price"],
                          "got_craving": likes(best), "over_budget_by": extra(best)})
        else:
            plans.append({"restaurant_id": r["id"], "restaurant": r["name"], "picks": picks,
                          "total": sum(x["price"] for x in picks), "cravings_met": matched, "over_budget": over,
                          "rating": r["rating"]})
    return sorted(plans, key=lambda x: (-x["cravings_met"], x["over_budget"], -x["rating"]))[:3]

# ---------- how much food is enough? ----------
LIGHT, PLENTY = 500, 900  # kcal each for one meal; roughly a quarter to under half of a 2,000 kcal day
COURSES = ("main", "side", "dessert", "starter")  # if there is too much, drop extras in this order

def around(u):
    """Open dishes in the user's city that are safe for them."""
    for i, d in core.DISHES.items():
        r = core.RESTAURANTS[d["restaurant_id"]]
        if r["city"] == u["city"] and core.is_open(r) and not core.unsafe(u, d):
            yield i, d

def typical(u):
    """Middle price and calories of each course near the user, for questions that name no dishes."""
    found = {}
    for i, d in around(u):
        found.setdefault(core.INFO[core.KIND[i]]["course"], []).append((core.about(d)["calories"], d["price"]))
    return {c: {"calories": round(median(x[0] for x in v)), "price": round(median(x[1] for x in v))} for c, v in found.items()}

def portion_check(u, people, sharing=True, counts=None):
    """Is this too much food? Uses the cart, or counts such as {"starter": 2, "main": 3}. An estimate, and it changes nothing."""
    if type(people) is not int or not 1 <= people <= 50:
        raise ValueError("People must be a whole number from 1 to 50")
    normal = typical(u)
    if counts:
        if any(c not in COURSES or type(n) is not int or not 0 <= n <= 50 for c, n in counts.items()):
            raise ValueError("Counts must be 0 to 50 starters, mains, sides or desserts")
        if missing := [c for c, n in counts.items() if n and c not in normal]:
            raise ValueError(f"No {missing[0]}s that fit your profile are available in {u['city']}")
        food = [{"name": c, "course": c, **normal[c]} for c, n in counts.items() for _ in range(n)]
    else:
        food = [{"name": x["name"], "course": core.INFO[core.KIND[x["dish_id"]]]["course"], "price": x["price"],
                 "calories": core.about(core.DISHES[x["dish_id"]])["calories"]}
                for x in core.cart(u)["items"] for _ in range(x["quantity"])]
    if not food:
        raise ValueError("Add dishes to the cart first, or say how many starters and mains")
    each = lambda items: sum(x["calories"] for x in items) / people
    mains = lambda items: sum(x["course"] == "main" for x in items)
    too_much = lambda items: each(items) > PLENTY or (not sharing and mains(items) > people)
    keep, drop = list(food), []
    while too_much(keep):
        spare = [x for x in keep if each([y for y in keep if y is not x]) >= LIGHT
                 and (sharing or x["course"] != "main" or mains(keep) > people)]
        if not spare:
            break
        out = min(spare, key=lambda x: (COURSES.index(x["course"]), -sum(y["name"] == x["name"] for y in keep), -x["price"]))
        keep.remove(out)
        drop.append(out)
    who, amount = f"{people} {'person' if people == 1 else 'people'}", f"about {round(each(food), -1):.0f} kcal each"
    saving = sum(x["price"] for x in drop)
    if too_much(food):
        verdict = "too_much"
        text = f"This is likely more than {who} will eat ({amount})."
        if drop:
            names = {n: sum(x["name"] == n for x in drop) for n in dict.fromkeys(x["name"] for x in drop)}
            text += f" You could leave out {', '.join(f'{n} × {name}' if name not in COURSES else f'{n} {name}' + ('s' if n > 1 else '') for name, n in names.items())}. Estimated saving: ₹{saving:,}."
    elif each(food) < LIGHT:
        verdict, text = "too_little", f"This may be light for {who} ({amount})."
        if "main" in normal:
            more = math.ceil((LIGHT * people - each(food) * people) / normal["main"]["calories"])
            text += f" About {more} more main{'s' if more > 1 else ''} would help."
    else:
        verdict, text = "about_right", f"This looks about right for {who} ({amount})."
    if not sharing and mains(food) < people:
        text += f" You're not sharing, and there {'is' if mains(food) == 1 else 'are'} {mains(food)} main{'' if mains(food) == 1 else 's'} for {who}."
    return {"verdict": verdict, "message": text, "calories_each": round(each(food), -1), "estimated_saving": saving,
            "basis": "Estimated from typical portions. Appetites vary."}

# ---------- is the price reasonable? ----------
ENOUGH, SHOPS = 5, 3  # say nothing about a price without this many similar dishes, from this many restaurants

def price_check(u, dish_id):
    """Compares a dish with the same dish nearby, by price for its estimated size."""
    d = core.details(u, dish_id)
    kind, rate = core.KIND[dish_id], lambda x, about: x["price"] / about["grams"]
    same = [(i, x, core.about(x)) for i, x in around(u) if core.KIND[i] == kind and i != dish_id]
    shops = {x["restaurant_id"] for _, x, _ in same}
    card = lambda i, x: {**core.view(u, x), "saves": d["price"] - x["price"]}
    better = sorted((x["price"], i) for i, x, a in same
                    if x["price"] <= d["price"] * 0.9 and a["grams"] >= d["grams"] and x["rating"] >= d["rating"] - 0.5)
    recipe = set(d["ingredients"])
    here = sorted((x["price"], i) for i, x in around(u) if x["restaurant_id"] == d["restaurant_id"] and x["price"] < d["price"]
                  and core.KIND[i] != kind and core.INFO[core.KIND[i]]["course"] == core.INFO[kind]["course"]
                  and x["veg_type"] == d["veg_type"] and len(recipe & set(core.INFO[core.KIND[i]]["ingredients"])) >= 3)
    result = {"dish": d["name"], "price": d["price"], "compared_with": len(same), "restaurants": len(shops),
              "better_value": [card(i, core.DISHES[i]) for _, i in better[:3]],
              "similar_here": [card(i, core.DISHES[i]) for _, i in here[:2]],
              "basis": "Compares price with estimated portion size. Recipes and quality differ between restaurants."}
    if len(same) < ENOUGH or len(shops) < SHOPS:
        return {**result, "better_value": [], "verdict": "not_enough_data",
                "message": f"There aren't enough {kind} dishes nearby to judge this price fairly."}
    middle = median(rate(x, a) for _, x, a in same)
    ratio, usual = rate(d, d) / middle, round(middle * d["grams"])
    verdict = "higher" if ratio >= 1.25 else "lower" if ratio <= 0.8 else "typical"
    text = {"higher": "costs more than most", "lower": "costs less than most", "typical": "is priced about the same as"}[verdict]
    message = f"At ₹{d['price']}, this {text} similar {kind} nearby. The middle price for this size is about ₹{usual} ({len(same)} dishes, {len(shops)} restaurants)."
    return {**result, "verdict": verdict, "message": message}
