import asyncio, os, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
B = os.getenv("BASE_URL", "http://127.0.0.1:8000")
async def main():
    tok = httpx.post(B+"/api/eval/token", json={"diet":"veg","allergens":["peanut"],"city":"Bengaluru"}).json()["token"]
    assert httpx.post(B+"/mcp", json={}).status_code == 401
    async with streamablehttp_client(B+"/mcp", headers={"Authorization": f"Bearer {tok}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            call = s.call_tool
            assert len((await s.list_tools()).tools) == 10
            res = await call("search_restaurants", {"max_price": 300, "min_spice": 3})
            dish = res.structuredContent["result"][0]["dishes"][0]["dish_id"]
            assert (await call("place_order", {"confirmation_id": "fake"})).isError
            from app.core import DISHES, unsafe
            me = {"diet": "veg", "allergens": ["peanut"]}
            bad = next(i for i, d in DISHES.items() if unsafe(me, d))
            w = (await call("why_not", {"dish_id": bad})).structuredContent
            assert w["blocked"] and w["swaps"] and not any(unsafe(me, DISHES[x["dish_id"]]) for x in w["swaps"])
            friends = [{"name": "Aisha", "diet": "jain"}, {"name": "Neha", "diet": "veg", "allergens": ["dairy"]}]
            g = (await call("plan_group_order", {"people": friends})).structuredContent["result"]
            assert g
            for pick, f in zip(g[0]["picks"], friends):
                assert not unsafe({"allergens": [], **f}, DISHES[pick["dish_id"]])
            assert not (await call("add_to_cart", {"dish_id": dish})).isError
            cid = (await call("preview_order", {"max_total": 300})).structuredContent["confirmation_id"]
            await call("add_to_cart", {"dish_id": dish, "quantity": 2})
            assert (await call("place_order", {"confirmation_id": cid})).isError  # cart changed
            cid = (await call("preview_order", {})).structuredContent["confirmation_id"]
            assert not (await call("place_order", {"confirmation_id": cid})).isError
            assert (await call("place_order", {"confirmation_id": cid})).isError  # reuse
    print("ALL PASSED")
asyncio.run(main())
