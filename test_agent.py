"""Group planning through the chat agent's tool. Needs no server and no AI key."""
import json, os
os.environ["DB_PATH"] = ":memory:"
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

for bad in ({"name": "Neha", "diet": "veg"}, {**neha, "allergens": ["mustard"]}):  # missing or uncheckable
    try:
        plan(bad)
    except ValueError:
        continue
    raise AssertionError(f"accepted {bad}")
# the page is told who the plan was checked for
call = {"id": "c1", "function": {"name": "plan_group_order", "arguments": json.dumps({"friends": [neha]})}}
replies = iter([{"content": "", "tool_calls": [call]}, {"content": "Here is a plan."}])
real_llm, agent.llm = agent.llm, lambda *a: {"choices": [{"message": next(replies)}]}
out = agent.chat(u, "Dinner for me and Neha, no dairy")
agent.llm = real_llm
assert out["reply"] == "Here is a plan."
assert [p["name"] for p in out["checked_for"]] == ["You", "Neha"] and out["checked_for"][1]["allergens"] == ["dairy"]

print("AGENT PASSED")
