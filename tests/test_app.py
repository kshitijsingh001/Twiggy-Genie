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

def _search(ui, text, city="Bengaluru"):
    ui.session_state["q"] = text; ui.run()
    next(x for x in ui.selectbox if x.label == "📍 City").set_value(city).run()

def test_streamlit_journey():
    ui = AppTest.from_file("../frontend/app.py", default_timeout=30).run()
    ui.text_input(key="se").set_value("ui@test.com"); ui.text_input(key="sp").set_value("password1"); ui.selectbox(key="diet").set_value("nonveg")
    def press(match): next(b for b in ui.button if match(b) and not b.disabled).click().run()
    press(lambda b: b.label == "Create account")
    _search(ui, "paneer")
    for label in ("Add +", "Preview order", "✅ Confirm and place order"): press(lambda b: b.label == label)
    press(lambda b: b.label == "View menu"); press(lambda b: b.label == "← Back to search")
    press(lambda b: b.label == "My orders")
    assert not ui.exception and not ui.error and any("PLACED" in m.value for m in ui.markdown)
    press(lambda b: b.label == "Cancel order"); press(lambda b: b.label == "Genie")
    assert not ui.exception and not ui.error
    press(lambda b: b.label == "Log out")
    ui.text_input(key="le").set_value("ui@test.com"); ui.text_input(key="lp").set_value("password1"); press(lambda b: b.label == "Log in")
    assert "token" in ui.session_state and not ui.exception

def test_voice_endpoint(monkeypatch):
    h, _ = client()
    assert "GROQ_API_KEY" in h.post("/api/transcribe", content=b"x").json()["detail"]
    async def fake(self, url, **kw): return httpx.Response(200, json={"text": "biryani in Delhi."})
    monkeypatch.setattr(httpx.AsyncClient, "post", fake); monkeypatch.setenv("GROQ_API_KEY", "test")
    assert h.post("/api/transcribe", content=b"wav").json() == {"text": "biryani in Delhi"}

def test_sections():
    h, _ = client()
    get = lambda **p: h.get("/api/catalog", params={"city": "All cities", "limit": 300, **p}).json()
    for name, kind in (("veg", "veg"), ("nonveg", "nonveg"), ("eggetarian", "egg"), ("jain", "veg")):
        assert {d["veg_type"] for d in get(section=name)["items"]} == {kind}
    r = get(q="idli dosa or veg biryani", section="nonveg")
    assert r["total"] == 0 and r["elsewhere"]["veg"] > 0
    names = " ".join(d["name"] for d in get(q="idli dosa or veg biryani", section="veg")["items"])
    assert all(w in names for w in ("Idli", "Dosa", "Biryani"))
    ui = AppTest.from_file("../frontend/app.py", default_timeout=30).run()
    ui.text_input(key="se").set_value("sec@test.com"); ui.text_input(key="sp").set_value("password1")
    next(b for b in ui.button if b.label == "Create account").click().run()
    ui.radio(key="section").set_value("nonveg").run()
    _search(ui, "masala dosa")
    assert any("Oops" in w.value for w in ui.warning)
    next(b for b in ui.button if b.label.startswith("🟢 Veg")).click().run()
    assert not ui.exception and any(b.label == "Add +" for b in ui.button)

def test_budget_warning_only_when_asked():
    ui = AppTest.from_file("../frontend/app.py", default_timeout=30).run()
    ui.text_input(key="se").set_value("bud@test.com"); ui.text_input(key="sp").set_value("password1")
    next(b for b in ui.button if b.label == "Create account").click().run()
    _search(ui, "paneer")
    add = lambda: next(b for b in ui.button if (b.label == "Add +" or b.label.startswith("In cart")) and not b.disabled).click().run()
    add(); add(); add()
    assert not any("Psst" in w.value for w in ui.warning)
    _search(ui, "paneer under 300")
    assert any("₹300 you asked for" in w.value for w in ui.warning)

def test_allergen_word_means_exclude():
    h, _ = client()
    for q in ("peanut allergen dishes", "peanut allergic", "allergy peanut", "show peanut allergen free dishes"):
        r = h.get("/api/catalog", params={"q": q, "city": "All cities", "limit": 300}).json()
        assert "No peanut" in r["chips"] and r["items"] and not any("peanut" in d["allergens"] for d in r["items"]), q

def test_city_rules():
    ui = AppTest.from_file("../frontend/app.py", default_timeout=30).run()
    ui.text_input(key="se").set_value("rules@test.com"); ui.text_input(key="sp").set_value("password1")
    next(b for b in ui.button if b.label == "Create account").click().run()
    box = lambda: next(x for x in ui.selectbox if x.label == "📍 City")
    seen = lambda: [m.value for m in ui.markdown if 'class="card"' in m.value]
    assert box().value is None and not seen()
    ui.session_state["q"] = "biryani under 300"; ui.run()
    assert box().value is None and not seen() and any("select your city" in i.value for i in ui.info)
    box().set_value("Bengaluru").run()
    assert not seen() and any(s.value == "No result found" for s in ui.subheader)
    ui.session_state["q"] = "biryani city = hyderabad"; ui.run()
    assert not ui.exception and box().value == "Hyderabad" and seen() and all("Hyderabad" in c for c in seen())

def test_smart_search(monkeypatch):
    import json
    from backend import catalog as cat
    h, _ = client()
    get = lambda q: h.get("/api/catalog", params={"q": q, "limit": 300}).json()
    reply = {"dishes": ["Gulab Jamun", "Rasmalai", "Made Up Dish"], "city": "Pune", "max_price": 200, "allergens": ["peanut", "bogus"]}
    monkeypatch.setattr(cat, "_ask", lambda q: json.dumps(reply)); monkeypatch.setenv("GROQ_API_KEY", "test")
    r = get("I am in the mood for something sweet over in Poona, not more than two hundred")
    assert r["asked_city"] == "Pune" and r["items"] and all(d["name"].split(" (")[0] in ("Gulab Jamun", "Rasmalai") and d["price"] <= 200 for d in r["items"])
    reply = {"dishes": [], "not_on_menu": True}
    assert get("sushi please")["total"] == 0
    def broken(q): raise OSError()
    monkeypatch.setattr(cat, "_ask", broken)
    assert get("paneer")["total"] > 0  # falls back to the rules

def test_llm_failure_is_readable(monkeypatch):
    async def bad(messages, tools): raise s.Fail("Groq error 429: rate limit")
    monkeypatch.setattr(agent, "llm", bad); monkeypatch.setenv("GROQ_API_KEY", "test")
    h, _ = client()
    r = h.post("/api/chat", json={"message": "dosa"})
    assert r.status_code == 400 and "429" in r.json()["detail"], (r.status_code, r.text)
