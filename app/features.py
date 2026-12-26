"""Why-not swaps and group planning. Safety comes from core.unsafe, so it is never relaxed."""
from . import core

def find_dish(u, name):
    """A dish id, or a name looked up in the user's city. Blocked dishes count too: that is the point."""
    if name in core.DISHES:
        return core.DISHES[name]
    q = name.strip().lower()
    local = [d for d in core.DISHES.values() if core.RESTAURANTS[d["restaurant_id"]]["city"] == u["city"]]
    hits = [d for d in local if d["name"].lower() == q] or [d for d in local if q and q in d["name"].lower()]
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
