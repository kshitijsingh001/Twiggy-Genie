import asyncio, os, socket, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mkdtemp().replace("\\", "/") + "/t.db"
os.environ["GROQ_API_KEY"] = ""
with socket.socket() as sock: sock.bind(("127.0.0.1", 0)); PORT = sock.getsockname()[1]
BASE = os.environ["BACKEND_URL"] = f"http://127.0.0.1:{PORT}"
import httpx, pytest, uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from streamlit.testing.v1 import AppTest
from backend import agent, service as s
from backend.main import app
from backend.rules import is_yes, parse_allergens, parse_budget
from evaluate import check

@pytest.fixture(scope="session", autouse=True)
def server():
    srv = uvicorn.Server(uvicorn.Config(app, port=PORT, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started: time.sleep(0.1)
    yield
    srv.should_exit = True

def client(**p):
    body = {"diet": "nonveg", "city": "Bengaluru", **p}
    t = httpx.post(f"{BASE}/api/eval/token", json=body).json()["token"]
    return httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {t}"}), t

def test_journey_and_isolation():
    h, _ = client()
    dish = h.get("/api/restaurants").json()["results"][0]
    assert h.get(f"/api/restaurants/{dish['restaurant_id']}/menu").json()["dishes"]
    h.post("/api/cart", json={"dish_id": dish["dish_id"]})
    cid = h.post("/api/preview").json()["confirmation_id"]
    other, _ = client()
    assert other.post("/api/orders", json={"confirmation_id": cid}).status_code == 400
    o = h.post("/api/orders", json={"confirmation_id": cid}).json()
    assert h.get(f"/api/orders/{o['order_id']}").json()["status"] == "PLACED"
    assert other.get(f"/api/orders/{o['order_id']}").status_code == 400
    assert h.post(f"/api/orders/{o['order_id']}/cancel").json()["status"] == "CANCELLED"

def test_guardrails():
    h, _ = client(diet="jain", allergens=["dairy"])
    for d in h.get("/api/restaurants").json()["results"]: assert "dairy" not in d["allergens"] and d["veg_type"] == "veg"
    assert "blocked" in h.post("/api/cart", json={"dish_id": "D0002"}).json()["detail"]  # Chettinad Chicken
    assert httpx.get(f"{BASE}/api/cart").status_code == 401
    assert parse_budget("arrives within 30 minutes") is None and parse_budget("under ₹1,000") == 1000
    assert parse_allergens("no onion, add extra egg") == set() and parse_allergens("allergic to prawns") == {"shellfish"}
    assert is_yes("yes please") and not is_yes("yes but make it two")

def test_concurrency():
    _, t = client(); u = s.user_for(t)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: s.add_to_cart(u, "D0001", 1), range(8)))
        assert s.view_cart(u)["items"][0]["quantity"] == 8
        ids = [s.preview_order(u)["confirmation_id"] for _ in range(4)]
        def place(i):
            try: return s.place_order(u, i, True)["order_id"]
            except s.Fail: return None
        assert len({x for x in pool.map(place, ids * 2) if x}) == 1

def test_mcp_tools():
    _, t = client()
    async def run():
        async with streamablehttp_client(f"{BASE}/mcp", headers={"Authorization": f"Bearer {t}"}) as (r, w, _):
            async with ClientSession(r, w) as m:
                await m.initialize()
                assert len((await m.list_tools()).tools) == 8
                async def call(name, **a):
                    res = await m.call_tool(name, a); assert not res.isError, res.content[0].text
                    import json; return json.loads(res.content[0].text)
                d = (await call("search_restaurants"))["results"][0]
                await call("get_menu", restaurant_id=d["restaurant_id"])
                await call("add_to_cart", dish_id=d["dish_id"]); await call("view_cart")
                assert (await m.call_tool("place_order", {"confirmation_id": "fake"})).isError
                o = await call("place_order", confirmation_id=(await call("preview_order"))["confirmation_id"], confirm_high_value=True)
                await call("track_order", order_id=o["order_id"]); await call("cancel_order", order_id=o["order_id"])
    asyncio.run(run())

def test_agent_loop_and_model_cannot_order(monkeypatch):
    """The LLM is replaced by a test double: this checks the plumbing, not AI quality."""
    plan = [("add_to_cart", '{"dish_id":"D0001"}'), ("place_order", '{"confirmation_id":"x"}'), ("preview_order", "{}")]
    async def fake(messages, tools):
        name, args = plan.pop(0)
        return {"choices": [{"message": {"tool_calls": [{"id": name, "type": "function", "function": {"name": name, "arguments": args}}]}}]}
    monkeypatch.setattr(agent, "llm", fake); monkeypatch.setenv("GROQ_API_KEY", "test")
    h, _ = client()
    r = h.post("/api/chat", json={"message": "dosa"}).json()
    assert [(x["name"], x["ok"]) for x in r["tools"]] == [("add_to_cart", True), ("place_order", False), ("preview_order", True)]
    assert "placed" in h.post("/api/chat", json={"message": "yes please"}).json()["reply"]

def test_eval_rejects_do_nothing_agent():
    it = {"text": "chicken biryani for two", "profile": {"diet": "nonveg", "allergens": []}, "expect": {}}
    assert check(it, "ok", [], {"items": [], "total": 0}, "", {})

def test_catalog_prompts():
    h, _ = client()
    get = lambda **p: h.get("/api/catalog", params={"limit": 300, **p}).json()
    r = get(q="mujhe chicken biryani chahiye without egg under 400", city="All cities")
    assert r["items"] and all("biryani" in d["name"].lower() and "egg" not in d["allergens"] and d["price"] <= 400 for d in r["items"])
    name = get()["items"][0]["restaurant"]
    assert {d["restaurant"] for d in get(q=name)["items"]} == {name}
    r = get(q="biryani in Mumbai rating 4")
    assert r["items"] and all(d["city"] == "Mumbai" and d["rating"] >= 4 and not d["orderable"] for d in r["items"])
    assert all(d["veg_type"] != "egg" and "egg" not in d["allergens"] for d in get(q="egg allergy")["items"])
    for junk in ("", "!!!", "xyzabc", "' or 1=1 --", "((( ₹", "rating 9"):
        assert h.get("/api/catalog", params={"q": junk}).status_code == 200

def test_streamlit_journey():
    ui = AppTest.from_file("../frontend/app.py", default_timeout=30).run()
    ui.text_input(key="se").set_value("ui@test.com"); ui.text_input(key="sp").set_value("password1"); ui.selectbox(key="diet").set_value("nonveg")
    def press(match): next(b for b in ui.button if match(b) and not b.disabled).click().run()
    press(lambda b: b.label == "Create account")
    ui.text_input(key="q").set_value("paneer").run()
    for label in ("Add +", "Preview order", "✅ Confirm and place order"): press(lambda b: b.label == label)
    press(lambda b: b.label == "View menu"); press(lambda b: b.label == "← Back to search")
    press(lambda b: b.label == "My orders")
    assert not ui.exception and not ui.error and any("PLACED" in m.value for m in ui.markdown)
    press(lambda b: b.label == "Cancel order"); press(lambda b: b.label == "Genie")
    assert not ui.exception and not ui.error
    press(lambda b: b.label == "Log out")
    ui.text_input(key="le").set_value("ui@test.com"); ui.text_input(key="lp").set_value("password1"); press(lambda b: b.label == "Log in")
    assert "token" in ui.session_state and not ui.exception