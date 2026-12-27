"""Portion check, price check and Food Detective. Needs no server and no AI key."""
import os
os.environ["DB_PATH"] = ":memory:"
from collections import Counter
from app import agent, core, features

u = core.user_for(core.create_user({"diet": "nonveg", "city": "Delhi", "allergens": []}))
check = features.portion_check
refused = lambda f, *a, **k: not_raised(f, a, k)

def not_raised(f, a, k):
    try:
        f(*a, **k)
    except ValueError:
        return True
    return False

# portions: more food never moves the verdict towards "too little", and the saving is what the dropped dishes cost
order = ["too_little", "about_right", "too_much"]
steps = [order.index(check(u, 4, counts={"main": n})["verdict"]) for n in range(1, 25)]
assert steps == sorted(steps) and set(steps) == {0, 1, 2}
big = check(u, 2, counts={"starter": 2, "main": 6})
assert big["verdict"] == "too_much" and big["estimated_saving"] > 0 and big["estimated_saving"] % features.typical(u)["main"]["price"] == 0
assert check(u, 2, sharing=False, counts={"main": 3})["verdict"] == "too_much"
assert "1 main for 3 people" in check(u, 3, sharing=False, counts={"main": 1, "starter": 9})["message"]
assert all(refused(check, u, n) for n in (0, -1, 51, "2", True)) and refused(check, u, 2) and refused(check, u, 2, counts={"main": -1})

pick = next(i for i, d in features.around(u) if core.KIND[i] == "Dal Makhani" and "(" not in d["name"])
core.add_to_cart(u, pick, 6)
cart = check(u, 2)
assert cart["verdict"] == "too_much" and cart["estimated_saving"] % core.DISHES[pick]["price"] == 0 and core.cart(u)["items"][0]["quantity"] == 6
assert agent.RUN["check_portions"](u, {"people": 4, "starters": 2, "mains": 3})["message"] == check(u, 4, counts={"starter": 2, "main": 3})["message"]

# prices: every dish in every city, checked against the claims made about it
verdicts = Counter()
for city in core.CITY:
    me = {**u, "city": city}
    for i, d in features.around(me):
        r = features.price_check(me, i)
        verdicts[r["verdict"]] += 1
        assert (r["verdict"] == "not_enough_data") == (r["compared_with"] < 5 or r["restaurants"] < 3)
        assert not (r["verdict"] == "not_enough_data" and r["better_value"])
        for x in r["better_value"]:
            assert core.KIND[x["dish_id"]] == core.KIND[i] and x["price"] < d["price"] and x["saves"] == d["price"] - x["price"]
            assert core.about(core.DISHES[x["dish_id"]])["grams"] >= core.about(d)["grams"]
        for x in r["similar_here"]:
            assert core.DISHES[x["dish_id"]]["restaurant_id"] == d["restaurant_id"] and x["price"] < d["price"]
assert set(verdicts) == {"higher", "typical", "lower", "not_enough_data"}
careful = {**u, "city": "Mumbai", "allergens": ["dairy"], "diet": "veg"}
for i, _ in features.around(careful):  # suggestions obey allergies too
    r = features.price_check(careful, i)
    assert not any(core.unsafe(careful, core.DISHES[x["dish_id"]]) for x in r["better_value"] + r["similar_here"])

for i, d in core.DISHES.items():  # every labelled allergen is traced to an ingredient
    facts = core.detective(d)
    assert sum(" comes from the " in f for f in facts) == len(d["allergens"]), d["name"]
print("VALUE PASSED", dict(verdicts))
