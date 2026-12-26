"""Run once from the project folder:  python update.py"""
from pathlib import Path

HOME = r'''import streamlit as st
from api import call
from style import card, e
from views import cart

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]

def deliver_to(city):
    if call("POST", "/api/city", json={"city": city}):
        st.session_state.flash = f"📍 Ab delivery {city} mein hogi"
        st.rerun()

def add(d, others):
    for i in others:  # a cart holds one restaurant: clear the other one first
        if not call("POST", "/api/cart", json={"dish_id": i["dish_id"], "quantity": -i["quantity"]}): return
    if call("POST", "/api/cart", json={"dish_id": d["dish_id"]}):
        st.session_state.flash = f"✅ {d['name']} cart mein add ho gaya"
        st.rerun()

def grid(data, items):
    st.markdown("".join(f'<span class="chip">{e(c)}</span>' for c in data["chips"]), unsafe_allow_html=True)
    st.caption(f"{data['total']} dishes mili · 🛡️ {data['hidden']} unsafe dishes chhupayi gayi")
    if not data["items"]: st.info("Kuch nahi mila. Chhota naam ya zyada budget try karein.")
    qty = {i["dish_id"]: i["quantity"] for i in items}
    cols = st.columns(3)
    for n, d in enumerate(data["items"]):
        with cols[n % 3]:
            card(d)
            others = [i for i in items if i["restaurant_id"] != d["restaurant_id"]]
            if not d["is_open"]: label = "Closed now"
            elif not d["orderable"]: label = f"Only in {d['city']}"
            elif others: label = "Replace cart"
            elif d["dish_id"] in qty: label = f"In cart: {qty[d['dish_id']]} ➕"
            else: label = "Add +"
            a, b = st.columns(2)
            if a.button(label, key=f"add{d['dish_id']}", disabled=not d["orderable"]): add(d, others)
            if b.button("View menu", key=f"menu{d['dish_id']}"):
                st.session_state.update(rid=d["restaurant_id"], rname=d["restaurant"], page="Restaurant", limit=24); st.rerun()
    if data["total"] > len(data["items"]) and st.button("Load more"):
        st.session_state.limit = st.session_state.get("limit", 24) + 24; st.rerun()

def show(me, restaurant=False):
    ss = st.session_state
    if "flash" in ss: st.toast(ss.pop("flash"))
    items = (call("GET", "/api/cart") or {}).get("items", [])
    main, side = st.columns([3, 1])
    with main:
        params = {"limit": min(ss.get("limit", 24), 300)}
        if restaurant:
            if st.button("← Back to search"):
                ss.update(page="Home", limit=24); st.rerun()
            st.header(ss.rname)
            params["restaurant_id"] = ss.rid
        else:
            picked = st.selectbox("📍 Deliver to", CITIES, index=CITIES.index(me["city"]), key=f"city{me['city']}")
            if picked != me["city"]:
                ss.last_q = ss.get("q", "")
                deliver_to(picked)
            q = st.text_input("Aaj kya khaoge?", placeholder="biryani in Delhi under 400, no egg", key="q")
            params["q"] = q
            if st.checkbox("Sab cities dikhao"): params["city"] = "All cities"
        data = call("GET", "/api/catalog", params=params)
        if data and not restaurant and "city" not in params:
            asked = data["chips"][-1]  # city named in the prompt
            if asked != me["city"]:
                if not items and q != ss.get("last_q"):
                    ss.last_q = q
                    deliver_to(asked)
                st.warning(f"Aap {asked} ke results dekh rahe hain, delivery {me['city']} mein hai.")
                if st.button(f"Deliver to {asked} (cart khaali hoga)"): deliver_to(asked)
        if data: grid(data, items)
    with side: cart.panel(me)
'''

SERVICE = '''
def set_city(u, city):
    with locked(u["id"]) as (c, u):
        if not c.execute(select(R.c.id).where(R.c.city == city)).first(): raise Fail("unknown city")
        if city != u["city"]:  # the old cart cannot be delivered to the new city
            c.execute(update(U).where(U.c.id == u["id"]).values(city=city, cart={}, pending=None))
        return {"city": city}
'''

ROUTE = '''class City(BaseModel): city: str
@app.post("/api/city")
def set_city(c: City, u=Depends(user)): return s.set_city(u, c.city)
'''

def edit(path, change):
    p = Path(path)
    old = p.read_text(encoding="utf-8")
    p.with_suffix(".py.bak").write_text(old, encoding="utf-8")
    p.write_text(change(old), encoding="utf-8")
    print("updated", path)

assert Path("frontend/views/home.py").exists(), "Run this inside the project folder"
assert '@app.get("/api/cart")' in Path("backend/main.py").read_text(encoding="utf-8"), "backend/main.py is not as expected"
edit("frontend/views/home.py", lambda t: HOME)
edit("backend/service.py", lambda t: t if "def set_city" in t else t + SERVICE)
edit("backend/main.py", lambda t: t if "/api/city" in t else t.replace('@app.get("/api/cart")', ROUTE + '@app.get("/api/cart")', 1))
print("Done. Stop the app (Ctrl+C) and start it again.")
