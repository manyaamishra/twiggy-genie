"""Group planning through the chat agent's tool. Needs no server and no AI key."""
import json, os
os.environ["DB_PATH"] = ":memory:"
import httpx
from app import agent, core

u = {"id": 1, "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 400}
plan = lambda *friends: agent.RUN["plan_group_order"](u, {"friends": list(friends)})
aisha, neha = {"name": "Aisha", "diet": "jain", "allergens": []}, {"name": "Neha", "diet": "veg", "allergens": ["dairy"]}

r = plan({"name": "Me", "diet": "nonveg"}, aisha, neha)  # the AI's version of the user is ignored
assert r["checked_for"][0] == {"name": "You", "diet": "veg", "allergens": ["peanut"]}
assert len(r["checked_for"]) == 3 and r["plans"]
for p in r["plans"]:
    for pick, who in zip(p["picks"], r["checked_for"]):
        assert not core.unsafe(who, core.DISHES[pick["dish_id"]])

for nut in ("nuts", "peanut", "tree_nut"):  # either kind blocks both
    r = plan({"name": "Ravi", "diet": "nonveg", "allergens": [nut]})
    assert r["checked_for"][1]["allergens"] == ["peanut", "tree_nut"]

r = plan({**neha, "allergens": ["kiwi", "tomato"]})  # what can be checked still is, and the rest is reported
assert r["checked_for"][1]["allergens"] == ["tomato"] and r["checked_for"][1]["NOT_checked_ask_restaurant"] == ["kiwi"]
assert all("tomato" not in core.INFO[core.KIND[p["picks"][1]["dish_id"]]]["ingredients"] for p in r["plans"])

for bad in ({"name": "Neha", "diet": "veg"}, {**neha, "allergens": "dairy"}):  # missing or malformed
    try:
        plan(bad)
    except ValueError:
        continue
    raise AssertionError(f"accepted {bad}")
# nothing found: only real, safe dishes are offered instead
for query, expected in (("paneer tikka", "paneer"), ("chicken curry pizza", "")):
    r = agent.RUN["search_restaurants"](u, {"query": query})
    assert r["results"] == [] and r["alternatives"]
    for d in (d for x in r["alternatives"] for d in x["dishes"]):
        assert expected in (d["name"] + d["restaurant"]).lower() and not core.unsafe(u, core.DISHES[d["dish_id"]])

r = agent.RUN["search_restaurants"](u, {"query": "biryani"})  # "Biryani Express 31" sells desserts
assert r["results"] == [] and "do not serve" in r["note"]

# the page is told who the plan was checked for
call = {"id": "c1", "function": {"name": "plan_group_order", "arguments": json.dumps({"friends": [neha]})}}
replies = iter([{"content": "", "tool_calls": [call]}, {"content": "Here is a plan."}])
real_llm, agent.llm = agent.llm, lambda *a: {"choices": [{"message": next(replies)}]}
out = agent.chat(u, "Dinner for me and Neha, no dairy")
agent.llm = real_llm
assert out["reply"] == "Here is a plan."
assert [p["name"] for p in out["checked_for"]] == ["You", "Neha"] and out["checked_for"][1]["allergens"] == ["dairy"]

# a slow or unreachable AI gives a clear error, not a crash
os.environ["LLM_API_KEY"] = "test"
real_post = agent.httpx.post
for problem, words in ((httpx.ReadTimeout("slow"), "too long"), (httpx.ConnectError("down"), "Could not reach")):
    def fail(*a, **k):
        raise problem
    agent.httpx.post = fail
    try:
        agent.chat(u, "hi")
    except ValueError as e:
        assert words in str(e)
    else:
        raise AssertionError("no error raised")
agent.httpx.post, agent.time.sleep = lambda *a, **k: httpx.Response(429, text="{raw}"), lambda s: None
try:
    agent.chat(u, "hi")
except ValueError as e:
    assert "usage limit" in str(e) and "raw" not in str(e)
else:
    raise AssertionError("no error raised")
agent.httpx.post = real_post

print("AGENT PASSED")
