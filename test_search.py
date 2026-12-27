"""Searching by dish must return that dish, never whatever a similarly named restaurant sells. Needs no server."""
import os
os.environ["DB_PATH"] = ":memory:"
from app import core

def user(city, diet="nonveg", allergens=()):
    return {"id": 1, "diet": diet, "allergens": list(allergens), "city": city, "budget": None}

def dishes(found):
    return {core.KIND[x["dish_id"]] for r in found["restaurants"] for x in r["dishes"]}

# the reported bug: no Bengaluru restaurant serves biryani, though one is called Biryani Express
r = core.find(user("Bengaluru", "veg", ["peanut"]), "biryani")
assert not r["restaurants"] and "Bengaluru" in r["note"] and "Hyderabad" in r["note"]
assert r["named"] and all("Biryani" in x["name"] for x in r["named"])

# every dish, searched by name in every city, returns only itself or dishes sharing all its words
for city in core.CITY:
    u = user(city)
    for kind in core.INFO:
        served = any(core.KIND[i] == kind and core.RESTAURANTS[d["restaurant_id"]]["city"] == city
                     and core.is_open(core.RESTAURANTS[d["restaurant_id"]]) for i, d in core.DISHES.items())
        found = dishes(core.find(u, kind))
        assert (kind in found) == served, (city, kind)
        assert all(set(core.split(kind)) - {"veg"} <= set(core.split(k)) for k in found), (city, kind, found)

hyd = user("Hyderabad")
for typed in ("biriyani", "Briyani", "BIRYANI", " biryani "):  # spelling, case and spaces
    assert dishes(core.find(hyd, typed)) == {"Egg Biryani", "Hyderabadi Chicken Biryani", "Mutton Biryani", "Paneer Biryani", "Veg Dum Biryani"}, typed
assert dishes(core.find(hyd, "veg biryani")) == {"Paneer Biryani", "Veg Dum Biryani"}
assert dishes(core.find(hyd, "non-veg biryani")) == {"Hyderabadi Chicken Biryani", "Mutton Biryani"}
assert dishes(core.find(user("Mumbai"), "vadapav")) == {"Vada Pav"} == dishes(core.find(user("Mumbai"), "vada pav"))
assert dishes(core.find(user("Bengaluru"), "sweets")) <= {k for i, k in core.KIND.items() if core.RESTAURANTS[core.DISHES[i]["restaurant_id"]]["cuisine"] == "Desserts"}
assert "hidden" in core.find(user("Hyderabad", "jain"), "mutton biryani")["note"]
assert "filters" in core.find(hyd, "biryani", max_price=1)["note"]
for nothing in ("pizza", "!!!", "xyzzy"):
    r = core.find(hyd, nothing)
    assert not r["restaurants"] and nothing in r["note"], nothing
name = next(r["name"] for r in core.RESTAURANTS.values() if r["city"] == "Hyderabad" and core.is_open(r))
assert name in {r["name"] for r in core.find(hyd, name)["named"]} | {r["name"] for r in core.find(hyd, name)["restaurants"]}
print("SEARCH PASSED")
